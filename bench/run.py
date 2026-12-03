"""Benchmark (AI-05). Writes bench/results/ only from the real engine (origin ENGINE).

    cd backend && uv run python ../bench/run.py            # real engine
    cd backend && uv run python ../bench/run.py --stub     # dry run, prints only
Add --hybrid to compare Gemini plans (needs <repo>/.env).
"""

from __future__ import annotations

import asyncio
import json
import sys
import time
from datetime import UTC, datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "backend")]

from app.agents.orchestrator import run_recovery  # noqa: E402
from app.domain.actions import PlanSource  # noqa: E402
from app.domain.incident import VehicleBreakdownIncident  # noqa: E402
from app.domain.world import World  # noqa: E402
from app.engine.simulator import DeterministicEngine  # noqa: E402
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
    ]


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


async def hybrid_row(engine, world, incident, llm):
    """AI plans only. A degraded run is not a result."""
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
    }
    if ranked:
        entry.update(ranked[0].result.metrics.model_dump())
    return entry


def llm_factory():
    from app.agents.budget import DailyLimit
    from app.agents.gemini_adapter import build_llm
    from app.config import get_settings

    settings = get_settings()
    daily = DailyLimit(settings.trace_daily_llm_call_limit)
    if build_llm(settings, daily) is None:
        raise SystemExit("--hybrid needs the Gemini settings in <repo>/.env")
    return settings.gemini_model, lambda: build_llm(settings, daily)


def main() -> int:
    stub = "--stub" in sys.argv
    if stub:
        sys.path.append(str(ROOT / "backend/tests/agents"))
        from stub_engine import StubEngine

        engine = StubEngine()
        print("STUB DRY RUN - not benchmark results")
    else:
        engine = DeterministicEngine()
    report = {}
    model, new_llm = llm_factory() if "--hybrid" in sys.argv else (None, None)
    try:
        for name, world, incident in cases():
            entry = report[name] = {"no_action": row(engine.impact(world, incident), 1)}
            entry["greedy"] = row(greedy_plan(engine, world, incident))
            for label, budget, width in (("search", 100, 6), ("search_expanded", 1000, 20)):
                start = time.perf_counter()
                found, used = search_plans(engine, world, incident, budget, beam_width=width)
                ms = round((time.perf_counter() - start) * 1000, 2)
                entry[label] = row(found[0] if found else None, used, ms)
            if new_llm:
                if len(report) > 1:
                    time.sleep(10)  # stay under the free-tier requests per minute
                entry["llm"] = asyncio.run(hybrid_row(engine, world, incident, new_llm()))
            print(
                f"{name:20}",
                "  ".join(f"{k}={v.get('objective_eur', '-')}" for k, v in entry.items()),
            )
    except NotImplementedError:
        print("The real engine is not implemented yet (SYS-03). Use --stub for a dry run.")
        return 1
    if not stub:
        out = ROOT / "bench/results" / f"{datetime.now(UTC):%Y%m%dT%H%M%SZ}.json"
        out.write_text(json.dumps({"origin": "ENGINE", "model": model, "cases": report}, indent=2))
        print(out)
    return 0


raise SystemExit(main())
