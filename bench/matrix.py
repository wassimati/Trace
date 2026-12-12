"""AI-08: arms at matched evaluation budgets, repeats, regret and the promotion gate.

    cd backend && uv run python ../bench/matrix.py --fake                     # no model calls
    cd backend && uv run python ../bench/matrix.py --budget 100 --repeats 3 --share 0.9

Pre-register budget, repeats and share in docs/decisions.md BEFORE the first live run, and do
not edit HELD_OUT after seeing results. Not included: a larger synthetic world and a separate
LLM+revision arm.
"""

from __future__ import annotations

import argparse
import asyncio
import hashlib
import json
import statistics
import sys
import time
from datetime import UTC, datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from run import DATA, ROOT, llm_factory, record_calls

from app.agents.budget import BudgetedLLM
from app.agents.fake_llm import FakeLLM
from app.agents.guided import guided_recovery
from app.domain.incident import VehicleBreakdownIncident
from app.domain.world import World
from app.engine.simulator import ENGINE_VERSION, DeterministicEngine
from app.recovery.analysis import enumerate_plans
from app.recovery.search import search_plans

# name: (breakdown minute, repair minutes, transfer processing minutes or None)
HELD_OUT = {
    "v2_repair_75": (500, 75, None),
    "v2_repair_150": (500, 150, None),
    "v2_early_0745": (465, 90, None),
    "v2_late_0828": (508, 90, None),
    "v2_transfer_25": (500, 90, 25),
    "v2_transfer_10": (500, 90, 10),
}


def case_hash() -> str:
    return hashlib.sha256(json.dumps(HELD_OUT, sort_keys=True).encode()).hexdigest()[:16]


def build(name: str):
    at, repair, transfer = HELD_OUT[name]
    data = json.loads((DATA / "worlds/demo_mini.json").read_text())
    if transfer is not None:
        data["rules"]["transfer_processing_min"] = transfer
    world = World.model_validate(data)
    incident = VehicleBreakdownIncident(
        target_vehicle_id="T-07", at=at, decision_time=at, repair_min=repair
    )
    return world, incident


AI_RESERVE = 20
"""Evaluations set aside for the AI rounds (D-88). The guided arm's deterministic search gets
`budget - AI_RESERVE`; each of the (at most 2) AI rounds extends the model's plans with
`AI_RESERVE // 2` evaluations, plus the model's own plans (at most 3 per round). The control
always gets exactly the guided arm's total, so both arms spend the same number of evaluations."""


def split(budget: int, ai_reserve: int | None) -> tuple[int, int]:
    """(search budget, round budget). `None` = the split of the 2026-12-05 run (budget // 2 for the
    search, budget // 4 per round), kept only to reproduce that run."""
    if ai_reserve is None:
        return budget // 2, budget // 4
    if not 0 < ai_reserve < budget:
        raise ValueError("ai_reserve must be between 0 and the budget")
    return budget - ai_reserve, max(1, ai_reserve // 2)


async def one_run(engine, world, incident, llm, budget: int, ai_reserve: int | None) -> dict:
    """Guided arm within about `budget` evaluations; the control gets exactly as many."""
    calls = record_calls(llm)
    started = time.monotonic()
    search_budget, round_budget = split(budget, ai_reserve)
    out = await guided_recovery(
        engine, world, incident, llm, search_budget=search_budget, round_budget=round_budget
    )
    seconds = round(time.monotonic() - started, 2)
    control, used = search_plans(engine, world, incident, out.evaluations)
    best = out.best.result.metrics
    only_ai = [i for i in out.ai_plans if i.result.feasible]
    return {
        "guided_eur": best.objective_eur,
        "guided_breaches": best.critical_breaches,
        "control_eur": control[0].result.metrics.objective_eur,
        "control_breaches": control[0].result.metrics.critical_breaches,
        "deterministic_eur": out.deterministic_best.result.metrics.objective_eur,
        "llm_only_eur": min((i.result.metrics.objective_eur for i in only_ai), default=None),
        "evaluations": out.evaluations,
        "control_evaluations": used,
        "llm_calls": llm.calls,
        "input_tokens": llm.input_tokens,
        "output_tokens": llm.output_tokens,
        "seconds": seconds,
        "degraded": out.degraded,
        "calls": calls,
        "plans": [i.plan.model_dump(mode="json") for i in out.ai_plans],
    }


def gate(cases: dict, share: float) -> dict:
    runs = [r for c in cases.values() for r in c["runs"]]
    valid = [r for r in runs if r["degraded"] is None]
    wins = sum(r["guided_eur"] <= r["control_eur"] for r in valid)
    better = sum(r["guided_eur"] < r["control_eur"] for r in valid)
    result = {
        "valid_runs": len(valid),
        "runs": len(runs),
        "beats_or_ties": wins,
        "strictly_better": better,
        "share_required": share,
        "share_ok": bool(valid) and wins / len(valid) >= share,
        "breaches_ok": all(r["guided_breaches"] <= r["control_breaches"] for r in valid),
        "retention_ok": all(r["guided_eur"] <= r["deterministic_eur"] for r in runs),
    }
    result["passed"] = (
        len(valid) == len(runs)
        and result["share_ok"]
        and result["breaches_ok"]
        and result["retention_ok"]
    )
    return result


def matrix(
    new_llm,
    budget: int,
    repeats: int,
    share: float,
    pause: float = 0.0,
    ai_reserve: int | None = AI_RESERVE,
    only: tuple[str, ...] | None = None,
) -> dict:
    cases = {}
    for name in only or tuple(HELD_OUT):
        world, incident = build(name)
        engine = DeterministicEngine()
        certificate = enumerate_plans(engine, world, incident, 20_000)
        runs = []
        for _ in range(repeats):
            time.sleep(pause)
            runs.append(
                asyncio.run(one_run(engine, world, incident, new_llm(), budget, ai_reserve))
            )
        known = [certificate.found[0].result.metrics.objective_eur] if certificate.found else []
        known += [r[k] for r in runs for k in ("guided_eur", "control_eur")]
        best = min(known)
        values = [r["guided_eur"] for r in runs]
        cases[name] = {
            "best_known_eur": best,
            "certificate_exhaustive": certificate.coverage.exhaustive,
            "guided_regret_mean": statistics.mean(values) - best,
            "guided_regret_worst": max(values) - best,
            "control_regret_worst": max(r["control_eur"] for r in runs) - best,
            "runs": runs,
        }
        row = cases[name]
        print(
            f"{name:16} best={best:g} guided_worst_regret={row['guided_regret_worst']:g}"
            f" control_worst_regret={row['control_regret_worst']:g}"
        )
    return {"cases": cases, "gate": gate(cases, share)}


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--budget", type=int, default=100)
    parser.add_argument("--repeats", type=int, default=3)
    parser.add_argument("--share", type=float, default=0.9)
    parser.add_argument("--fake", action="store_true")
    parser.add_argument("--ai-reserve", type=int, default=AI_RESERVE)
    parser.add_argument(
        "--cases",
        default="",
        help="comma-separated HELD_OUT names (default all); for completing a matrix over several "
        "days within the free-tier daily limit: merge the files with matrix_combine.py",
    )
    parser.add_argument(
        "--legacy-split", action="store_true", help="reproduce the 2026-12-05 split (budget // 2)"
    )
    args = parser.parse_args()
    ai_reserve = None if args.legacy_split else args.ai_reserve
    only = tuple(c for c in args.cases.split(",") if c) or None
    if only and set(only) - set(HELD_OUT):
        parser.error(f"unknown cases: {sorted(set(only) - set(HELD_OUT))}")
    search_budget, round_budget = split(args.budget, ai_reserve)
    if args.fake:
        model, new_llm, pause = "fake", lambda: BudgetedLLM(FakeLLM('{"plans": []}')), 0.0
    else:
        model, new_llm = llm_factory()
        pause = 10.0
    report = matrix(new_llm, args.budget, args.repeats, args.share, pause, ai_reserve, only)
    report["meta"] = {
        "model": model,
        "budget": args.budget,
        "split": {
            "rule": "legacy budget//2" if ai_reserve is None else "budget - ai_reserve (D-88)",
            "ai_reserve": ai_reserve,
            "guided_search_budget": search_budget,
            "round_budget": round_budget,
            "control": "exactly the guided arm's total evaluations",
        },
        "repeats": args.repeats,
        "held_out_hash": case_hash(),
        "cases_run": list(only or HELD_OUT),
        "engine_version": ENGINE_VERSION,
        "timestamp": datetime.now(UTC).isoformat(),
        "data": "synthetic",
    }
    print("gate:", report["gate"])
    if not args.fake:
        folder = ROOT / "bench/results/matrix"
        folder.mkdir(parents=True, exist_ok=True)
        path = folder / f"{datetime.now(UTC):%Y%m%dT%H%M%SZ}.json"
        path.write_text(json.dumps(report, indent=2))
        print(path)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
