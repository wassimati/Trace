"""ENG-07 before/after comparison of the positioning-deadline cost (no database).

    uv run --directory backend python ../scripts/bench_positioning.py [--budget 100]

Both objectives are evaluated by the same engine build and the same, unchanged recovery code
(greedy_plan, search_plans, rank) through a thin EnginePort over the snapshot engine:

* `before`: demo_mini.v2.json (no positioning deadline; equals engine 1.0.0 results).
* `after`:  demo_mini_fx06.v2.json (L-14 deadline 11:10, standard tariff 50.00 + 2.00/min).

Scenarios: the T-07 breakdown (09:20, repair 90 min) as in the golden demo, and the same with
T-05 unavailable (the ENG-06 stale-plan demo, where the FX-06 plan won). For each it prints
the search's ranking under each objective, then the UNION of candidates evaluated under both
objectives (identical candidate set), the recommendation over a grid of base and per-minute
rates (sensitivity), and the mean evaluate() time on both snapshots. All values are SYNTHETIC
modelled costs, EUR minor units.
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1] / "backend"
sys.path.insert(0, str(BACKEND))

from app.domain.incident import VehicleBreakdownIncident  # noqa: E402
from app.domain.v2.snapshot import WorldSnapshotV2  # noqa: E402
from app.engine.snapshot_engine import SnapshotEngine  # noqa: E402
from app.recovery.greedy import greedy_plan  # noqa: E402
from app.recovery.scoring import rank  # noqa: E402
from app.recovery.search import search_plans  # noqa: E402

SNAPSHOTS = BACKEND / "app/data/snapshots"
INCIDENT = VehicleBreakdownIncident(
    target_vehicle_id="T-07", at=500, repair_min=90, decision_time=500
)


class Port:
    """EnginePort over a prepared snapshot (v1-shaped results; same core, same objective)."""

    def __init__(self, snapshot: WorldSnapshotV2) -> None:
        self.engine = SnapshotEngine()
        self.prepared = self.engine.prepare(snapshot)
        self.world = self.prepared.world
        self.count = 0
        self.evaluations = {}

    def impact(self, world, incident):
        from app.domain.actions import NoAction, PlanSource, RecoveryPlan

        plan = RecoveryPlan(id="P-NO_ACTION", source=PlanSource.NO_ACTION, actions=(NoAction(),))
        return self.evaluate(world, incident, plan)

    def evaluate(self, world, incident, plan):
        self.count += 1
        ev = self.engine.evaluate(self.prepared, incident, plan)
        self.evaluations[plan.id] = (plan, ev)
        return ev.detail

    def options_for_leg(self, world, leg_id):
        return self.engine.engine.options_for_leg(self.world, leg_id)

    def alternatives(self, world, shipment_id):
        return self.engine.engine.alternatives(self.world, shipment_id)


def load(name: str, t05_unavailable: bool) -> WorldSnapshotV2:
    doc = json.loads((SNAPSHOTS / name).read_text())
    if t05_unavailable:
        for v in doc["vehicles"]:
            if v["id"] == "T-05":
                v["available_until"] = 400
    return WorldSnapshotV2.model_validate(doc)


def with_rate(snapshot: WorldSnapshotV2, base: int, per_min: int) -> WorldSnapshotV2:
    costs = snapshot.costs.model_copy(
        update={"positioning_late_base": base, "positioning_late_per_min": per_min}
    )
    return snapshot.model_copy(update={"costs": costs})


def run(snapshot: WorldSnapshotV2, budget: int) -> dict:
    port = Port(snapshot)
    t = time.perf_counter()
    port.impact(port.world, INCIDENT)
    greedy = greedy_plan(port, port.world, INCIDENT)
    found, _used = search_plans(port, port.world, INCIDENT, max_simulations=budget)
    ranked = rank([*([greedy] if greedy else []), *found])
    seconds = time.perf_counter() - t
    return {"port": port, "ranked": ranked, "evaluations": port.count, "seconds": seconds}


def describe(plan) -> str:
    out = []
    for a in plan.actions:
        d = a.model_dump()
        kind = d.pop("type")
        out.append(kind + "(" + ",".join(f"{k}={v}" for k, v in d.items()) + ")")
    return " + ".join(out)


def row(plan, ev) -> dict:
    m = ev.metrics
    pos = [p for p in ev.positioning if p.late_min > 0]
    return {
        "plan": describe(plan),
        "feasible": ev.feasible,
        "objective": m.objective.amount_minor,
        "action_cost": m.action_cost.amount_minor,
        "penalty": m.penalty.amount_minor,
        "positioning": [
            {"leg": p.leg_id, "late_min": p.late_min, "penalty": int(p.penalty)} for p in pos
        ],
    }


def overhead(n: int = 2000) -> dict:
    """Mean evaluate() time of the same plan on both snapshots (engine cost of the term)."""
    from app.domain.actions import PlanSource, ReassignLegs, RecoveryPlan

    plan = RecoveryPlan(
        id="P-FX06",
        source=PlanSource.SEARCH,
        actions=(ReassignLegs(leg_ids=("L-12",), vehicle_id="T-03", driver_id="D-03"),),
    )
    out = {}
    for name in ("demo_mini.v2.json", "demo_mini_fx06.v2.json"):
        port = Port(load(name, False))
        for _ in range(200):  # warm-up
            port.engine.evaluate(port.prepared, INCIDENT, plan)
        t = time.perf_counter()
        for _ in range(n):
            port.engine.evaluate(port.prepared, INCIDENT, plan)
        out[name] = round(1e6 * (time.perf_counter() - t) / n, 1)
    return {"evaluate_mean_us": out, "runs": n}


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--budget", type=int, default=100)
    args = parser.parse_args()
    report = {"budget": args.budget, "scenarios": []}
    for label, t05 in (("golden demo breakdown", False), ("T-05 unavailable", True)):
        before_s = load("demo_mini.v2.json", t05)
        after_s = load("demo_mini_fx06.v2.json", t05)
        before, after = run(before_s, args.budget), run(after_s, args.budget)
        # identical candidate set: every plan either search evaluated, under both objectives
        plans = {}
        for r in (before, after):
            for plan, _ in r["port"].evaluations.values():
                plans.setdefault(describe(plan), plan)
        b_port, a_port = Port(before_s), Port(after_s)
        union = []
        for key in sorted(plans):
            plan = plans[key]
            b = b_port.engine.evaluate(b_port.prepared, INCIDENT, plan)
            a = a_port.engine.evaluate(a_port.prepared, INCIDENT, plan)
            union.append(
                {
                    "plan": key,
                    "feasible": a.feasible,
                    "before": b.metrics.objective.amount_minor,
                    "after": a.metrics.objective.amount_minor,
                    "positioning_penalty": sum(int(p.penalty) for p in a.positioning),
                }
            )
        union.sort(key=lambda x: (not x["feasible"], x["after"], x["plan"]))
        sensitivity = []
        for base, per_min in [(b, m) for b in (0, 5000) for m in (0, 10, 20, 50, 200, 1000)]:
            r = run(with_rate(after_s, base, per_min), args.budget)
            best = r["ranked"][0]
            ev = r["port"].evaluations[best.plan.id][1]
            sensitivity.append(
                {
                    "base": base,
                    "per_min": per_min,
                    "recommended": describe(best.plan),
                    "objective": ev.metrics.objective.amount_minor,
                }
            )
        report["scenarios"].append(
            {
                "scenario": label,
                "before": {
                    "evaluations": before["evaluations"],
                    "ms": round(1000 * before["seconds"], 1),
                    "top": [
                        row(e.plan, before["port"].evaluations[e.plan.id][1])
                        for e in before["ranked"][:5]
                    ],
                },
                "after": {
                    "evaluations": after["evaluations"],
                    "ms": round(1000 * after["seconds"], 1),
                    "top": [
                        row(e.plan, after["port"].evaluations[e.plan.id][1])
                        for e in after["ranked"][:5]
                    ],
                },
                "identical_candidates": union,
                "sensitivity": sensitivity,
            }
        )
    report["overhead"] = overhead()
    print(json.dumps(report, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
