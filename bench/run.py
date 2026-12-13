"""Benchmark (AI-05). Writes bench/results/ only from the real engine (origin ENGINE).

    cd backend && uv run python ../bench/run.py            # real engine
    cd backend && uv run python ../bench/run.py --stub     # dry run, prints only
Add --hybrid to compare Gemini plans, or --guided for the search-guided revision (AI-07).
Both need <repo>/.env.
"""

from __future__ import annotations

import asyncio
import hashlib
import json
import platform
import subprocess
import sys
import time
from datetime import UTC, datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "backend")]

from app.agents.guided import guided_recovery  # noqa: E402
from app.agents.intake import investigate  # noqa: E402
from app.agents.orchestrator import run_recovery  # noqa: E402
from app.config import APP_VERSION  # noqa: E402
from app.domain.actions import PlanSource  # noqa: E402
from app.domain.incident import ClarificationRequest, VehicleBreakdownIncident  # noqa: E402
from app.domain.world import World  # noqa: E402
from app.engine.simulator import ENGINE_VERSION, DeterministicEngine  # noqa: E402
from app.recovery.greedy import greedy_plan  # noqa: E402
from app.recovery.scoring import rank  # noqa: E402
from app.recovery.search import search_plans  # noqa: E402

DATA = ROOT / "backend/app/data"


def cases():
    base = json.loads((DATA / "worlds/demo_mini.json").read_text())
    incident = json.loads((DATA / "scenarios/incident_t07_breakdown.json").read_text())

    def case(name, repair=90, edit=None):
        world = json.loads(json.dumps(base))
        if edit:
            edit(
                {k: {x["id"]: x for x in world[k]} for k in ("vehicles", "drivers", "shipments")},
                world,
            )
        return (
            name,
            World.model_validate(world),
            VehicleBreakdownIncident.model_validate({**incident, "repair_min": repair}),
        )

    def no_dry(ix, world):
        ix["vehicles"]["T-05"]["available_until"] = 0

    def no_truck(ix, world):
        for v, pallets in (("T-02", 4), ("T-03", 1), ("T-05", 1)):
            ix["vehicles"][v]["capacity_pallets"] = pallets

    def small_dry(ix, world):
        ix["vehicles"]["T-05"]["capacity_pallets"] = 6

    def short_shift(ix, world):
        ix["drivers"]["D-03"]["shift_end"] = 760

    def loose(ix, world):
        for s in world["shipments"]:
            s["deadline"] = 1200

    def slow_transfer(ix, world):
        world["rules"]["transfer_processing_min"] = 35

    def d02_short(ix, world):
        ix["drivers"]["D-02"]["shift_end"] = 860

    def all_critical(ix, world):
        for s in world["shipments"]:
            s["priority"] = "CRITICAL"

    held_out = [  # frozen 2026-12-04: do not tune search or prompts against these
        case("heldout_repair_120", 120),
        case("heldout_slow_transfer", edit=slow_transfer),
        case("heldout_d02_short", edit=d02_short),
        case("heldout_all_critical", edit=all_critical),
    ]
    return [
        case("demo"),
        case("repair_10_slack", 10),
        case("repair_30", 30),
        case("repair_240", 240),
        case("repair_unknown", None),
        case("no_dry_truck", edit=no_dry),
        case("no_eligible_truck", edit=no_truck),
        case("small_dry_truck", edit=small_dry),
        case("short_driver_shift", edit=short_shift),
        case("loose_deadlines", edit=loose),
        *held_out,
    ]


# (name, report, should ask for clarification) - run with the no-key parser
TEXT_CASES = (
    ("clear_report", "T-07 cooling failed at 08:20, repair 90 minutes", False),
    ("ambiguous_vehicle", "The reefer at North broke down at 08:20", True),
    ("two_vehicles", "T-07 or T-03 failed at 08:20, repair 90 minutes", True),
    ("missing_repair", "T-07 cooling failed at 08:20", True),
    ("unknown_vehicle", "T-99 failed at 08:20, repair 90 minutes", True),
)


def intake_report() -> dict:
    world = cases()[0][1]
    out = {}
    for name, text, expect in TEXT_CASES:
        got = asyncio.run(investigate(world, text))
        asked = isinstance(got, ClarificationRequest)
        out[name] = {
            "expected_clarification": expect,
            "asked": asked,
            "ok": asked == expect,
            "parser": "rule_based",  # no model is called here
        }
    return out


def row(item, simulations=None, ms=None):
    if item is None:
        return {"result": "no feasible plan", "simulations": simulations}
    result = getattr(item, "result", item)
    return {
        **result.metrics.model_dump(),
        "feasible": result.feasible,
        "simulations": simulations,
        "ms": ms,
    }


def sha(text: str) -> str:
    return hashlib.sha256(text.encode()).hexdigest()[:16]


def record_calls(llm) -> list[dict]:
    """Keep what was sent to the model and what came back. Synthetic data only."""
    calls: list[dict] = []
    generate = llm.generate

    async def recording(*, system, prompt, schema):
        call = {"system_sha256": sha(system), "prompt_sha256": sha(prompt), "prompt": prompt}
        calls.append(call)
        reply = await generate(system=system, prompt=prompt, schema=schema)
        call["reply"] = reply.text
        return reply

    llm.generate = recording
    return calls


async def hybrid_row(engine, world, incident, llm):
    """AI plans only. A degraded run is not a result."""
    calls = record_calls(llm)
    out = await run_recovery(engine, world, incident=incident, llm=llm, hybrid_requested=True)
    plans = [c for c in out.candidates if c.plan.source == PlanSource.LLM]
    ranked = rank(plans)
    entry = {
        "degraded": out.llm_degraded,
        "llm_plans": len(plans),
        "llm_infeasible": len(plans) - len(ranked),
        "llm_calls": out.llm_calls,
        "input_tokens": out.input_tokens,
        "output_tokens": out.output_tokens,
        "plans": [
            {
                "plan": c.plan.model_dump(mode="json"),
                "feasible": c.result.feasible,
                "objective_eur": c.result.metrics.objective_eur,
            }
            for c in plans
        ],
        "calls": calls,
    }
    if ranked:
        entry.update(ranked[0].result.metrics.model_dump())
    return entry


async def guided_row(engine, world, incident, llm):
    """AI-07 arm, plus a search-only control given at least as many evaluations."""
    calls = record_calls(llm)
    out = await guided_recovery(engine, world, incident, llm)
    control, used = search_plans(engine, world, incident, out.evaluations)
    return {
        **out.best.result.metrics.model_dump(),
        "degraded": out.degraded,
        "rounds": out.rounds,
        "simulations": out.evaluations,
        "llm_calls": llm.calls,
        "best_source": out.best.plan.source.value,
        "deterministic_objective_eur": out.deterministic_best.result.metrics.objective_eur,
        "control_search_objective_eur": control[0].result.metrics.objective_eur
        if control
        else None,
        "control_simulations": used,
        "plans": [
            {
                "plan": i.plan.model_dump(mode="json"),
                "feasible": i.result.feasible,
                "objective_eur": i.result.metrics.objective_eur,
            }
            for i in out.ai_plans
        ],
        "calls": calls,
    }


def llm_factory():
    """Live clients that spend from the application's shared daily budget (D-90): PostgreSQL
    `trace_llm_take`, the same counter as the API, workers and V1 runs. A live run without
    TRACE_DATABASE_URL is refused instead of counting on its own."""
    from app.agents.gemini_adapter import build_llm
    from app.config import get_settings
    from app.platform.llm_budget import SharedBudgetRequired, require_shared

    settings = get_settings()
    try:
        daily = require_shared(settings)
    except SharedBudgetRequired as exc:
        raise SystemExit(str(exc)) from None
    if build_llm(settings, daily) is None:
        raise SystemExit("--hybrid needs the Gemini settings in <repo>/.env")
    return settings.gemini_model, lambda: build_llm(settings, daily)


SEARCH_BUDGETS = (("search", 100, 6), ("search_expanded", 1000, 20))


def git_commit() -> str | None:
    try:
        out = subprocess.run(
            ["git", "-C", str(ROOT), "rev-parse", "--short", "HEAD"],
            capture_output=True,
            text=True,
            check=True,
        )
    except (OSError, subprocess.CalledProcessError):
        return None
    return out.stdout.strip() or None


def main() -> int:
    stub = "--stub" in sys.argv
    started = datetime.now(UTC)
    clock = time.perf_counter()
    if stub:
        sys.path.append(str(ROOT / "backend/tests/agents"))
        from stub_engine import StubEngine

        engine = StubEngine()
        print("STUB DRY RUN - not benchmark results")
    else:
        engine = DeterministicEngine()
    report = {}
    guided = "--guided" in sys.argv
    model, new_llm = llm_factory() if "--hybrid" in sys.argv or guided else (None, None)
    try:
        for name, world, incident in cases():
            entry = report[name] = {"no_action": row(engine.impact(world, incident), 1)}
            entry["greedy"] = row(greedy_plan(engine, world, incident))
            for label, budget, width in SEARCH_BUDGETS:
                start = time.perf_counter()
                found, used = search_plans(engine, world, incident, budget, beam_width=width)
                ms = round((time.perf_counter() - start) * 1000, 2)
                entry[label] = row(found[0] if found else None, used, ms)
            if new_llm and not guided:
                if len(report) > 1:
                    time.sleep(10)  # stay under the free-tier requests per minute
                entry["llm"] = asyncio.run(hybrid_row(engine, world, incident, new_llm()))
            if guided:
                if len(report) > 1:
                    time.sleep(10)
                g = entry["guided"] = asyncio.run(guided_row(engine, world, incident, new_llm()))
                print(
                    f"  guided: best={g['objective_eur']} from {g['best_source']}"
                    f" deterministic={g['deterministic_objective_eur']}"
                    f" control={g['control_search_objective_eur']} calls={g['llm_calls']}"
                    f" degraded={g['degraded']}"
                )
            print(
                f"{name:20}",
                "  ".join(f"{k}={v.get('objective_eur', '-')}" for k, v in entry.items()),
            )
    except NotImplementedError:
        print("The real engine is not implemented yet (SYS-03). Use --stub for a dry run.")
        return 1
    intake = intake_report()
    print("intake", f"{sum(v['ok'] for v in intake.values())}/{len(intake)} as expected")
    if not stub:
        run_id = f"{started:%Y%m%dT%H%M%SZ}"
        world = cases()[0][1]
        meta = {
            "run_id": run_id,
            "created_at": started.isoformat(),
            "duration_ms": round((time.perf_counter() - clock) * 1000),
            "mode": "HYBRID" if model else "DETERMINISTIC",
            "engine_version": ENGINE_VERSION,
            "app_version": APP_VERSION,
            "git_commit": git_commit(),
            "world_id": world.world_id,
            "world_version": world.version,
            "case_count": len(report),
            "seed": None,  # every approach is deterministic; no randomness to seed
            "search_budgets": {
                label: {"max_simulations": b, "beam_width": w} for label, b, w in SEARCH_BUDGETS
            },
            "python": platform.python_version(),
        }
        out = ROOT / "bench/results" / f"{run_id}.json"
        out.write_text(
            json.dumps(
                {
                    "origin": "ENGINE",
                    "model": model,
                    "meta": meta,
                    "cases": report,
                    "intake": intake,
                },
                indent=2,
            )
        )
        print(out)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
