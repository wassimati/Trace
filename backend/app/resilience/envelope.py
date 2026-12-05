"""Safety envelope: absorbable delay per connection. Ticket RES-03.

For each cargo connection of a plan (consecutive legs of a shipment's route, after the plan's
transfers), how many extra minutes of delay on the inbound leg the plan absorbs before its
outcome changes (feasibility, critical breaches or objective €). FEATURE_SPECS.md §1.4.

Delay is injected with engine v1's own HOLD_DEPARTURE on the inbound leg, set to the leg's
current delay plus d: a hold fixes the earliest departure at planned + hold, so the inbound leg
departs exactly d minutes later than in the plan. Then:

1. evaluate a coarse grid d = 0, step, 2·step, … up to the probe limit;
2. if the outcome is monotone over the grid (unchanged, then changed and never back), bisect
   between the last unchanged and the first changed point to 1 minute;
3. otherwise report no number for that connection.

Probe limit: holds are capped at `rules.max_hold_min`, plans at 4 actions, and a leg that
has departed at decision time cannot be held. A connection that
cannot be probed, never changes within the limit, or is not monotone is listed in `skipped`
with the reason, because `ConnectionEnvelope` carries only a definite number.
"""

from __future__ import annotations

import itertools
from dataclasses import dataclass, field

from app.domain.actions import HoldDeparture, NoAction, PlanSource, RecoveryPlan, TransferShipment
from app.domain.incident import VehicleBreakdownIncident
from app.domain.results import ShipmentStatus, SimulationResult
from app.domain.v2.adapter import snapshot_to_world, to_minor
from app.domain.v2.analysis import ConnectionEnvelope, Provenance, SafetyEnvelope
from app.domain.v2.snapshot import WorldSnapshotV2, content_hash
from app.domain.world import World
from app.recovery.ports import EnginePort
from app.recovery.scoring import make_plan

MAX_ACTIONS = 4  # RecoveryPlan limit


@dataclass(frozen=True)
class Skipped:
    source_leg_id: str
    target_leg_id: str
    reason: str


def connections(world: World, plan: RecoveryPlan) -> list[tuple[str, str]]:
    """Consecutive (inbound, outbound) legs of every shipment route, after the plan's transfers."""
    moved = {
        (a.shipment_id, a.from_leg): a.to_leg
        for a in plan.actions
        if isinstance(a, TransferShipment)
    }
    pairs: set[tuple[str, str]] = set()
    for s in world.shipments:
        route = [moved.get((s.id, leg), leg) for leg in s.leg_ids]
        pairs.update(itertools.pairwise(route))
    return sorted(pairs)


def _outcome(r: SimulationResult) -> tuple[bool, int, int]:
    return (r.feasible, r.metrics.critical_breaches, to_minor(r.metrics.objective_eur, "objective"))


def _with_delay(plan: RecoveryPlan, leg_id: str, hold: int) -> RecoveryPlan:
    kept = tuple(
        a
        for a in plan.actions
        if not isinstance(a, NoAction) and not (isinstance(a, HoldDeparture) and a.leg_id == leg_id)
    )
    actions = (*kept, HoldDeparture(leg_id=leg_id, minutes=hold)) if hold else kept
    if not actions:
        return make_plan(PlanSource.NO_ACTION, (NoAction(),))
    return make_plan(PlanSource.SEARCH, actions)


@dataclass
class _Probe:
    """Evaluates the plan with d extra minutes on one inbound leg, once per d."""

    engine: EnginePort
    world: World
    incident: VehicleBreakdownIncident
    plan: RecoveryPlan
    leg_id: str
    current_delay: int
    base: SimulationResult
    cache: dict[int, SimulationResult] = field(default_factory=dict)

    def at(self, d: int) -> SimulationResult:
        if d == 0:
            return self.base
        if d not in self.cache:
            variant = _with_delay(self.plan, self.leg_id, self.current_delay + d)
            self.cache[d] = self.engine.evaluate(self.world, self.incident, variant)
        return self.cache[d]

    def unchanged(self, d: int) -> bool:
        return _outcome(self.at(d)) == _outcome(self.base)


def _binding(base: SimulationResult, changed: SimulationResult, target: str) -> str:
    """What the extra delay broke first, in the plan's own terms."""
    if changed.feasible != base.feasible:
        return "HARD_CONSTRAINT"
    before = {o.shipment_id: o for o in base.shipment_outcomes}
    for o in changed.shipment_outcomes:
        missed_here = (
            o.status == ShipmentStatus.UNFULFILLED and o.missed_connection_leg_id == target
        )
        if missed_here and before[o.shipment_id].status != ShipmentStatus.UNFULFILLED:
            return "TRANSFER_CUTOFF"
    if any(o.late_min > before[o.shipment_id].late_min for o in changed.shipment_outcomes):
        return "DEADLINE"
    return "COST"


def safety_envelope(
    snapshot: WorldSnapshotV2,
    engine: EnginePort,
    incident: VehicleBreakdownIncident,
    plan: RecoveryPlan,
    *,
    engine_version: str,
    step: int = 10,
) -> tuple[SafetyEnvelope, tuple[Skipped, ...]]:
    """(envelope with one number per probed connection, connections without a number)."""
    if step <= 0:
        raise ValueError("step must be positive")
    world = snapshot_to_world(snapshot).world
    base = engine.evaluate(world, incident, plan)
    origins = {base.origin.value}
    delay = {
        t.leg_id: (t.dep - t.planned_dep) if t.dep is not None else None for t in base.leg_timings
    }
    limit = world.rules.max_hold_min
    extra_actions = 0 if any(isinstance(a, NoAction) for a in plan.actions) else len(plan.actions)

    out: list[ConnectionEnvelope] = []
    skipped: list[Skipped] = []
    for source, target in connections(world, plan):
        current = delay.get(source)
        has_hold = any(isinstance(a, HoldDeparture) and a.leg_id == source for a in plan.actions)
        if current is None:
            skipped.append(Skipped(source, target, "inbound leg does not run in this plan"))
            continue
        if world.leg(source).planned_dep <= incident.decision_time:
            skipped.append(Skipped(source, target, "inbound leg already departed"))
            continue
        room = limit - current
        if room <= 0:
            skipped.append(
                Skipped(source, target, f"already {current} min late (hold cap {limit})")
            )
            continue
        if not has_hold and extra_actions >= MAX_ACTIONS:
            skipped.append(Skipped(source, target, "plan already has 4 actions"))
            continue

        probe = _Probe(engine, world, incident, plan, source, current, base)
        points = [*range(0, room, step), room]
        changed = [not probe.unchanged(d) for d in points]
        if not any(changed):
            skipped.append(Skipped(source, target, f"absorbs at least {room} min (probe limit)"))
            continue
        first = changed.index(True)
        if not all(changed[first:]):
            skipped.append(Skipped(source, target, "outcome is not monotone over the grid"))
            continue
        lo, hi = points[first - 1], points[first]  # first > 0: d = 0 is the base itself
        while hi - lo > 1:
            mid = (lo + hi) // 2
            if probe.unchanged(mid):
                lo = mid
            else:
                hi = mid
        out.append(
            ConnectionEnvelope(
                source_leg_id=source,
                target_leg_id=target,
                absorbable_delay_min=lo,
                binding_constraint=_binding(base, probe.at(hi), target),
            )
        )
        origins.update(r.origin.value for r in probe.cache.values())

    if len(origins) > 1:
        raise ValueError(f"mixed result origins in one envelope: {sorted(origins)}")
    envelope = SafetyEnvelope(
        provenance=Provenance(
            origin=base.origin.value,
            snapshot_hash=content_hash(snapshot),
            engine_version=engine_version,
        ),
        connections=tuple(out),
    )
    return envelope, tuple(skipped)
