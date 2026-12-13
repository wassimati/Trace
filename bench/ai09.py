"""AI-09: pre-registered evaluation of strategist/2 (docs/ai/AI-09-protocol.md).

    cd backend && uv run python ../bench/ai09.py --fake                  # offline, no request
    cd backend && TRACE_DATABASE_URL=... uv run python ../bench/ai09.py --cases v2_repair_75
    cd backend && uv run python ../bench/ai09.py combine A.json B.json   # offline

Implements the protocol as registered; nothing here may change after the first live run (a
change = AI-09b with a new registration). Fixed by the protocol:

* cases: AI-08's six held-out cases (`matrix.HELD_OUT`, hash 838180c7fcaa0ca6), as V2
  snapshots of demo_mini with the case's rule, synthetic data;
* AI arm: `compute_recover` (search budget 100) + strategist/2 (`AiStep`, menu <= 40
  evaluations, <= 2 model calls), every evaluation counted by the snapshot port;
* control: `compute_recover` alone with search budget = the AI arm's total evaluations;
* objective: (critical breaches, EUR) as `rank`;
* valid run: the model answered (no budget refusal, timeout or provider error). A reply that
  failed validation is an answer: the run is valid and its AI arm has no AI plan;
* gate: share of valid runs with AI best <= control best >= 0.9, never more critical breaches
  than the control, all 18 runs valid (incomplete = not passed).

Live runs spend from the shared daily budget (D-90) and refuse to start when the model, the
strategist source or the conditions differ from the registration.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
import time
from datetime import UTC, datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from matrix import HELD_OUT, build, case_hash
from run import DATA, ROOT

PROTOCOL = "AI-09"
MODEL = "gemini-3.1-flash-lite"
VERSION = "strategist/2"
BUDGET = 100
REPEATS = 3
SHARE = 0.9
MAX_CALLS = 2
STRATEGIST_SHA256 = "56565de8f0a7d8cfb2bcc23f88d8c49123cf1af3679a714e45664306a79a776b"
"""sha256 of backend/app/agents/strategist_v2.py as registered (commit bc562d0)."""
KEYS = (
    "protocol",
    "model",
    "version",
    "strategist_sha256",
    "budget",
    "repeats",
    "menu_limit",
    "max_calls",
    "held_out_hash",
    "engine_version",
)


def strategist_sha() -> str:
    path = ROOT / "backend/app/agents/strategist_v2.py"
    return hashlib.sha256(path.read_bytes()).hexdigest()


def snapshot(name: str):
    """The case as a V2 snapshot: demo_mini with the case's transfer rule (as AI-08's world)."""
    from app.domain.v2.snapshot import WorldSnapshotV2

    data = json.loads((DATA / "snapshots/demo_mini.v2.json").read_text())
    transfer = HELD_OUT[name][2]
    if transfer is not None:
        data["rules"]["transfer_processing_min"] = transfer
    return WorldSnapshotV2.model_validate(data)


def key(item) -> tuple:
    m = item.result.metrics
    return (m.critical_breaches, m.objective_eur)


def menu_coverage(name: str) -> dict:
    """Deterministic, before any request: is every action of the case's best known plan
    (exhaustive enumeration, as AI-08's certificate) in strategist/2's menu?"""
    from app.agents.strategist_v2 import MENU_LIMIT
    from app.engine.simulator import DeterministicEngine
    from app.recovery.analysis import enumerate_plans
    from app.recovery.search import candidate_actions

    world, incident = build(name)
    engine = DeterministicEngine()
    certificate = enumerate_plans(engine, world, incident, 20_000)
    menu = candidate_actions(engine, world, incident)[:MENU_LIMIT]
    if not certificate.found:
        return {"best_known_eur": None, "covered": None, "menu_size": len(menu)}
    best = certificate.found[0]
    actions = [a for a in best.plan.actions if a.type != "NO_ACTION"]
    return {
        "best_known_eur": best.result.metrics.objective_eur,
        "exhaustive": certificate.coverage.exhaustive,
        "covered": all(a in menu for a in actions),
        "menu_size": len(menu),
    }


def one_run(name: str, llm, model_id: str) -> dict:
    from app.engine.recover_run import compute_recover
    from app.engine.snapshot_engine import SnapshotEngine
    from app.platform.ai_recover import AiStep

    snap = snapshot(name)
    _, incident = build(name)
    started = time.monotonic()
    engine = SnapshotEngine()
    step = AiStep(llm, model_id, version=VERSION)
    step.bind(snap)
    ai = compute_recover(engine, engine.prepare(snap), incident, BUDGET, extra=step.step)
    total = ai.port.count
    fresh = SnapshotEngine()
    control = compute_recover(fresh, fresh.prepare(snap), incident, total)
    info = step.annotate(ai)
    degraded = step.failure if step.failure not in (None, "INVALID_OUTPUT") else None
    return {
        "ai_eur": ai.best.result.metrics.objective_eur,
        "ai_breaches": ai.best.result.metrics.critical_breaches,
        "control_eur": control.best.result.metrics.objective_eur,
        "control_breaches": control.best.result.metrics.critical_breaches,
        "ai_not_worse": key(ai.best) <= key(control.best),
        "ai_strictly_better": key(ai.best) < key(control.best),
        "best_is_ai": info["recommended_is_ai"],
        "ai_evaluations": total,
        "control_evaluations": control.port.count,
        "plans_proposed": info["plans_proposed"],
        "plans_feasible": info["plans_feasible"],
        "best_ai_eur": next(
            (
                c.result.metrics.objective_eur
                for c in ai.unique
                if c.plan.id == info["best_ai_plan_id"]
            ),
            None,
        ),
        "requests": info["requests"],
        "failure": step.failure,
        "degraded": degraded,
        "seconds": round(time.monotonic() - started, 2),
        "replies": [o.raw_text for o in step.outputs],  # synthetic data only
    }


def gate(cases: dict) -> dict:
    runs = [r for c in cases.values() for r in c["runs"]]
    valid = [r for r in runs if r["degraded"] is None]
    wins = sum(r["ai_not_worse"] for r in valid)
    out = {
        "valid_runs": len(valid),
        "runs": len(runs),
        "required_runs": len(HELD_OUT) * REPEATS,
        "ai_not_worse": wins,
        "ai_strictly_better": sum(r["ai_strictly_better"] for r in valid),
        "best_is_ai": sum(r["best_is_ai"] for r in valid),
        "share_required": SHARE,
        "share_ok": bool(valid) and wins / len(valid) >= SHARE,
        "breaches_ok": all(r["ai_breaches"] <= r["control_breaches"] for r in valid),
    }
    out["passed"] = (
        len(valid) == len(runs) == out["required_runs"] and out["share_ok"] and out["breaches_ok"]
    )
    return out


def evaluate(new_llm, model_id: str, only, pause: float) -> dict:
    cases = {}
    for name in only or tuple(HELD_OUT):
        coverage = menu_coverage(name)  # before any request for this case
        runs = []
        for _ in range(REPEATS):
            time.sleep(pause)
            runs.append(one_run(name, new_llm(), model_id))
        cases[name] = {"menu_coverage": coverage, "runs": runs}
        print(
            f"{name:16} "
            + " ".join(f"{'-' if r['degraded'] else r['ai_eur']}/{r['control_eur']}" for r in runs)
        )
    return {"cases": cases, "gate": gate(cases)}


def meta(model_id: str, only) -> dict:
    from app.agents.strategist_v2 import MENU_LIMIT
    from app.engine.simulator import ENGINE_VERSION

    return {
        "protocol": PROTOCOL,
        "model": model_id,
        "version": VERSION,
        "strategist_sha256": strategist_sha(),
        "budget": BUDGET,
        "repeats": REPEATS,
        "menu_limit": MENU_LIMIT,
        "max_calls": MAX_CALLS,
        "held_out_hash": case_hash(),
        "engine_version": ENGINE_VERSION,
        "cases_run": list(only or HELD_OUT),
        "timestamp": datetime.now(UTC).isoformat(),
        "data": "synthetic",
    }


def fake_llm():
    from app.agents.budget import BudgetedLLM
    from app.agents.fake_llm import FakeLLM
    from app.agents.strategist_v2 import Selection
    from app.platform import llm_sources as src

    pick = json.dumps({"plans": [{"ids": ["M1", "M2"], "rationale": "fake"}]})
    inner = BudgetedLLM(FakeLLM(pick, pick), max_calls=MAX_CALLS)
    return src.TrackedLLM(inner, src.RECORDED, Selection, purpose="benchmark")


def live_factory():
    """Live clients on the shared daily budget; refuses anything but the registered setup."""
    from app.agents.strategist_v2 import Selection
    from app.config import get_settings
    from app.platform.llm_budget import SharedBudgetRequired, model_client, require_shared

    settings = get_settings()
    if not settings.llm_enabled:
        raise SystemExit("live AI-09 needs TRACE_LLM_ENABLED=true and the Gemini key in .env")
    if settings.gemini_model != MODEL:
        raise SystemExit(f"registered model is {MODEL}, not {settings.gemini_model}")
    try:
        daily = require_shared(settings)
    except SharedBudgetRequired as exc:
        raise SystemExit(str(exc)) from None
    return lambda: model_client(
        settings, purpose="benchmark", validator=Selection, daily=daily, max_calls=MAX_CALLS
    )


def combine(paths: list[str]) -> dict:
    """Pool valid runs of files with identical registered conditions (oldest first); the first
    REPEATS valid runs of each case count, by this fixed rule. Missing runs = incomplete."""
    reports = [json.loads(Path(p).read_text()) for p in paths]
    first = {k: reports[0]["meta"].get(k) for k in KEYS}
    for p, r in zip(paths, reports, strict=True):
        if {k: r["meta"].get(k) for k in KEYS} != first:
            raise SystemExit(f"{p}: different registered conditions, not combined")
    pooled: dict[str, dict] = {}
    for r in reports:
        for name, case in r["cases"].items():
            row = pooled.setdefault(name, {"menu_coverage": case["menu_coverage"], "runs": []})
            row["runs"] += [x for x in case["runs"] if x["degraded"] is None]
    missing = {n: REPEATS - len(pooled.get(n, {"runs": []})["runs"]) for n in HELD_OUT}
    missing = {n: m for n, m in missing.items() if m > 0}
    cases = {n: {**c, "runs": c["runs"][:REPEATS]} for n, c in pooled.items()}
    result = gate(cases) if cases else {"passed": False}
    result["passed"] = bool(result.get("passed")) and not missing
    return {
        "conditions": first,
        "missing_valid_runs": missing,
        "complete": not missing,
        "gate": result,
    }


def main(argv: list[str] | None = None) -> int:
    argv = sys.argv[1:] if argv is None else argv
    if argv[:1] == ["combine"]:
        print(json.dumps(combine(argv[1:]), indent=2))
        return 0
    parser = argparse.ArgumentParser()
    parser.add_argument("--fake", action="store_true", help="FakeLLM, no request, no file")
    parser.add_argument("--cases", default="", help="comma-separated HELD_OUT names")
    args = parser.parse_args(argv)
    only = tuple(c for c in args.cases.split(",") if c) or None
    if only and set(only) - set(HELD_OUT):
        parser.error(f"unknown cases: {sorted(set(only) - set(HELD_OUT))}")
    if args.fake:
        report = evaluate(fake_llm, "fake", only, 0.0)
        report["meta"] = meta("fake", only)
        print("gate (FAKE, not a result):", report["gate"])
        return 0
    if strategist_sha() != STRATEGIST_SHA256:
        raise SystemExit("strategist_v2.py differs from the registered version: register AI-09b")
    report = evaluate(live_factory(), MODEL, only, 10.0)
    report["meta"] = meta(MODEL, only)
    folder = ROOT / "bench/results/ai09"
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / f"{datetime.now(UTC):%Y%m%dT%H%M%SZ}.json"
    path.write_text(json.dumps(report, indent=2))
    print("gate:", report["gate"])
    print(path)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
