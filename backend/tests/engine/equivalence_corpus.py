"""ENG-03 equivalence corpus: every engine output a recovery analysis can see, as digests.

Performance work must not change a single result. This module evaluates a fixed corpus and
reduces each output to a sha256 of its full JSON form:

* every plan the bounded search evaluates (feasible or not, budget below), plus no action and
  the greedy plan, on the v1 demo World (both deadhead readings), the v2 demo snapshot, and
  generated snapshots (`app/data/snapshot_generator.py`, 50 vehicles, seeds 7 and 11, three
  incidents each);
* the ranked search output (plan ids and objectives, in order: ranking and tie-breaking);
* `options_for_leg` for every leg and `alternatives` for every shipment.

`equivalence_reference.json` holds these digests as produced by the engine BEFORE the ENG-03
hot-path changes (commit bcbd8da, ENGINE_VERSION 1.0.0). It is a regression lock against that
earlier implementation, not a golden oracle: it says nothing about whether the results are
right (that is `tests/golden/` and the hand-computed tests), only that they did not change.
Regenerate it only from a commit whose engine is the accepted reference, never to make a
failing comparison pass:

    cd backend && uv run python -m tests.engine.equivalence_corpus --write
"""

from __future__ import annotations

import argparse
import hashlib
import json
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path

from app.data.snapshot_generator import generate
from app.domain.incident import VehicleBreakdownIncident
from app.domain.v2.snapshot import WorldSnapshotV2
from app.domain.world import World
from app.engine.simulator import DeterministicEngine
from app.engine.snapshot_engine import SnapshotEngine
from app.recovery.greedy import greedy_plan
from app.recovery.search import search_plans

DATA = Path(__file__).resolve().parents[2] / "app/data"
REFERENCE = Path(__file__).with_name("equivalence_reference.json")
DEMO_BUDGET = 400
GENERATED_BUDGET = 120


def _sha(value: object) -> str:
    text = json.dumps(value, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(text.encode()).hexdigest()


def _v1(result) -> object:
    return result.model_dump(mode="json")


def _v2(ev) -> object:
    return {
        "provenance": ev.provenance.model_dump(mode="json"),
        "plan_id": ev.plan_id,
        "source": ev.source.value,
        "feasible": ev.feasible,
        "metrics": ev.metrics.model_dump(mode="json"),
        "violations": [v.model_dump(mode="json") for v in ev.violations],
        "unchecked": list(ev.unchecked),
        "not_modelled": list(ev.not_modelled),
        "detail": None if ev.detail is None else ev.detail.model_dump(mode="json"),
        "detail_omitted": ev.detail_omitted,
    }


class _Recorder:
    """EnginePort that records the digest of every evaluation, in call order."""

    def __init__(self, evaluate, impact, options, alternatives, dump) -> None:
        self._evaluate, self._impact, self._dump = evaluate, impact, dump
        self.options_for_leg, self.alternatives = options, alternatives
        self.seen: list[list[str]] = []

    def _keep(self, plan_id: str, out, v1_view):
        self.seen.append([plan_id, _sha(self._dump(out))])
        return v1_view(out)

    def impact(self, world, incident):
        return self._keep("P-NO_ACTION", self._impact(incident), self._v1_view)

    def evaluate(self, world, incident, plan):
        return self._keep(plan.id, self._evaluate(incident, plan), self._v1_view)

    @staticmethod
    def _v1_view(out):
        return getattr(out, "detail", out)


@dataclass(frozen=True)
class Case:
    name: str
    kind: str  # "v1" or "v2"
    world: object
    incident: VehicleBreakdownIncident
    budget: int
    engine: object = None


def _demo_incident() -> VehicleBreakdownIncident:
    return VehicleBreakdownIncident.model_validate_json(
        (DATA / "scenarios/incident_t07_breakdown.json").read_text()
    )


GENERATED_INCIDENTS = {
    # The ENG-03 benchmark incident: V-001 runs the first linehaul, whose shipment transfers.
    "a": VehicleBreakdownIncident(
        id="INC-EQ-A", target_vehicle_id="V-001", at=300, repair_min=240, decision_time=300
    ),
    # Repair duration unknown: the broken vehicle's remaining legs are cancelled.
    "b": VehicleBreakdownIncident(
        id="INC-EQ-B", target_vehicle_id="V-001", at=300, repair_min=None, decision_time=300
    ),
    # Another vehicle, later in the day, shorter repair.
    "c": VehicleBreakdownIncident(
        id="INC-EQ-C", target_vehicle_id="V-006", at=330, repair_min=90, decision_time=330
    ),
}


def cases() -> Iterator[Case]:
    demo_v1 = World.model_validate_json((DATA / "worlds/demo_mini.json").read_text())
    demo_v2 = WorldSnapshotV2.model_validate_json(
        (DATA / "snapshots/demo_mini.v2.json").read_text()
    )
    inc = _demo_incident()
    yield Case("v1-demo", "v1", demo_v1, inc, DEMO_BUDGET, DeterministicEngine())
    yield Case(
        "v1-demo-turnaround",
        "v1",
        demo_v1,
        inc,
        DEMO_BUDGET,
        DeterministicEngine(turnaround_after_deadhead=True),
    )
    yield Case("v2-demo", "v2", demo_v2, inc, DEMO_BUDGET)
    for seed in (7, 11):
        snap = generate(seed=seed, vehicles=50)
        for key, incident in GENERATED_INCIDENTS.items():
            yield Case(f"v2-gen50-s{seed}-{key}", "v2", snap, incident, GENERATED_BUDGET)


def run_case(case: Case, engine: SnapshotEngine | None = None) -> dict:
    """Digests for one case. `engine` overrides the v2 engine (for A/B tests)."""
    if case.kind == "v1":
        eng = case.engine
        world = case.world
        rec = _Recorder(
            lambda i, p: eng.evaluate(world, i, p),
            lambda i: eng.impact(world, i),
            eng.options_for_leg,
            eng.alternatives,
            _v1,
        )
        options_world, options_engine = world, eng
    else:
        eng = engine or SnapshotEngine()
        prepared = eng.prepare(case.world)
        world = prepared.world
        rec = _Recorder(
            lambda i, p: eng.evaluate(prepared, i, p),
            lambda i: eng.impact(prepared, i),
            lambda w, leg_id: eng.engine.options_for_leg(world, leg_id),
            lambda w, sid: eng.engine.alternatives(world, sid),
            _v2,
        )
        options_world, options_engine = world, eng.engine

    rec.impact(world, case.incident)
    greedy = greedy_plan(rec, world, case.incident)
    found, used = search_plans(rec, world, case.incident, case.budget)
    options = {
        lg.id: [
            o.model_dump(mode="json") for o in options_engine.options_for_leg(options_world, lg.id)
        ]
        for lg in options_world.legs
    }
    alternatives = {
        s.id: [o.model_dump(mode="json") for o in options_engine.alternatives(options_world, s.id)]
        for s in options_world.shipments
    }
    return {
        "evaluations": rec.seen,
        "greedy": None if greedy is None else greedy.plan.id,
        "search_used": used,
        "search_ranked": [[e.plan.id, e.result.metrics.objective_eur] for e in found],
        "options_for_leg": _sha(options),
        "alternatives": _sha(alternatives),
    }


def compute() -> dict:
    return {case.name: run_case(case) for case in cases()}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--write", action="store_true", help=f"write {REFERENCE.name}")
    a = ap.parse_args()
    out = compute()
    if a.write:
        REFERENCE.write_text(json.dumps(out, indent=1, sort_keys=True) + "\n")
        print(f"wrote {REFERENCE} ({sum(len(c['evaluations']) for c in out.values())} evaluations)")
    else:
        print(json.dumps({k: len(v["evaluations"]) for k, v in out.items()}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
