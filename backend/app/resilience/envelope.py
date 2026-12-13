"""Safety envelope: absorbable delay per connection. Ticket RES-03.

For each cargo connection of a plan (consecutive legs of a shipment's route, after the plan's
transfers), how many extra minutes of delay on the inbound leg the plan absorbs before its
outcome changes (feasibility, critical breaches or objective €). FEATURE_SPECS.md §1.4.

Delay is injected with engine v1's own HOLD_DEPARTURE on the inbound leg, set to the leg's
current delay plus d: a hold fixes the earliest departure at planned + hold, so the inbound leg
departs exactly d minutes later than in the plan. The injected hold's own fee is not a
consequence of the delay, so it is taken out of every compared and reported objective. Then:

1. evaluate a coarse grid d = 0, step, 2·step, … up to the probe limit;
2. if the outcome is monotone over the grid (unchanged, then changed and never back), bisect
   between the last unchanged and the first changed point to 1 minute (THRESHOLD);
3. no change anywhere up to the limit: LOWER_BOUND (absorbs at least the limit);
4. changes and changes back: NON_MONOTONE, the grid and no number.

A connection that cannot be probed is UNAVAILABLE with a reason code: the inbound leg has
departed at decision time (LEG_DEPARTED), does not run in the plan (NOT_RUN), is already at the
hold cap `rules.max_hold_min` (HOLD_CAP), or the plan already has 4 actions (MAX_ACTIONS).
Every connection appears exactly once in the envelope (contract D-75/D-76).
"""

from __future__ import annotations

import itertools
from collections.abc import Callable
from dataclasses import dataclass, field

from app.domain.actions import HoldDeparture, NoAction, PlanSource, RecoveryPlan, TransferShipment
from app.domain.incident import Incident
from app.domain.results import ShipmentStatus, SimulationResult
from app.domain.v2.adapter import snapshot_to_world, to_minor
from app.domain.v2.analysis import (
    ConnectionEnvelope,
    EnvelopePoint,
    EnvelopeStatus,
    Provenance,
    SafetyEnvelope,
)
from app.domain.v2.common import Money
from app.domain.v2.snapshot import WorldSnapshotV2, content_hash
from app.domain.world import World
from app.recovery.ports import EnginePort
from app.recovery.scoring import make_plan

MAX_ACTIONS = 4  # RecoveryPlan limit
RESOLUTION_MIN = 1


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


def _outcome(r: SimulationResult, probe_fee: float = 0.0) -> tuple[bool, int, int]:
    """(feasible, critical breaches, objective in minor units). `probe_fee` is the action cost
    the probe itself added: the injected HOLD_DEPARTURE only models a late arrival, so its own
    hold fee is not a consequence of the delay and is taken out (RES-03 review: with any hold
    fee > 0 every connection otherwise "changed" at 1 minute)."""
    objective = to_minor(r.metrics.objective_eur - probe_fee, "objective")
    return (r.feasible, r.metrics.critical_breaches, objective)


def _point(d: int, r: SimulationResult, probe_fee: float = 0.0) -> EnvelopePoint:
    feasible, breaches, objective = _outcome(r, probe_fee)
    return EnvelopePoint(
        delay_min=d,
        feasible=feasible,
        critical_breaches=breaches,
        objective=Money(amount_minor=objective, currency="EUR"),
    )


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
    incident: Incident
    plan: RecoveryPlan
    leg_id: str
    current_delay: int
    base: SimulationResult
    checkpoint: Callable[[], None]
    cache: dict[int, SimulationResult] = field(default_factory=dict)

    def at(self, d: int) -> SimulationResult:
        if d == 0:
            return self.base
        if d not in self.cache:
            self.checkpoint()
            variant = _with_delay(self.plan, self.leg_id, self.current_delay + d)
            self.cache[d] = self.engine.evaluate(self.world, self.incident, variant)
        return self.cache[d]

    def fee(self, d: int) -> float:
        """Action cost the injected hold added at delay d (0 at d = 0, or when the plan already
        holds this leg: the probe then only lengthens that hold)."""
        return max(0.0, self.at(d).metrics.action_cost_eur - self.base.metrics.action_cost_eur)

    def outcome(self, d: int) -> tuple[bool, int, int]:
        return _outcome(self.at(d), self.fee(d))

    def point(self, d: int) -> EnvelopePoint:
        return _point(d, self.at(d), self.fee(d))

    def unchanged(self, d: int) -> bool:
        return self.outcome(d) == _outcome(self.base)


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


def _unavailable(source: str, target: str, reason: str) -> ConnectionEnvelope:
    return ConnectionEnvelope(
        source_leg_id=source,
        target_leg_id=target,
        status=EnvelopeStatus.UNAVAILABLE,
        reason=reason,
        evaluations_used=0,
    )


def _probe_connection(probe: _Probe, source: str, target: str, room: int, step: int):
    points = [*range(0, room, step), room]
    grid = tuple(probe.point(d) for d in points)
    changed = [not probe.unchanged(d) for d in points]
    common = {
        "source_leg_id": source,
        "target_leg_id": target,
        "tested_max_delay_min": room,
        "resolution_min": RESOLUTION_MIN,
        "grid": grid,
    }
    if not any(changed):
        return ConnectionEnvelope(
            **common,
            status=EnvelopeStatus.LOWER_BOUND,
            absorbable_delay_min=room,
            evaluations_used=len(probe.cache),
        )
    first = changed.index(True)
    if not all(changed[first:]):
        return ConnectionEnvelope(
            **common,
            status=EnvelopeStatus.NON_MONOTONE,
            first_changed=grid[first],
            evaluations_used=len(probe.cache),
        )
    lo, hi = points[first - 1], points[first]  # first > 0: d = 0 is the base itself
    while hi - lo > RESOLUTION_MIN:
        mid = (lo + hi) // 2
        if probe.unchanged(mid):
            lo = mid
        else:
            hi = mid
    return ConnectionEnvelope(
        **common,
        status=EnvelopeStatus.THRESHOLD,
        absorbable_delay_min=lo,
        binding_constraint=_binding(probe.base, probe.at(hi), target),
        first_changed=probe.point(hi),
        evaluations_used=len(probe.cache),
    )


def safety_envelope(
    snapshot: WorldSnapshotV2,
    engine: EnginePort,
    incident: Incident,
    plan: RecoveryPlan,
    *,
    engine_version: str,
    step: int = 10,
    checkpoint: Callable[[], None] = lambda: None,
) -> SafetyEnvelope:
    """One row per connection of `plan`, each with an explicit status."""
    if step <= 0:
        raise ValueError("step must be positive")
    world = snapshot_to_world(snapshot).world
    checkpoint()
    base = engine.evaluate(world, incident, plan)
    origins = {base.origin.value}
    delay = {
        t.leg_id: (t.dep - t.planned_dep) if t.dep is not None else None for t in base.leg_timings
    }
    limit = world.rules.max_hold_min
    extra_actions = 0 if any(isinstance(a, NoAction) for a in plan.actions) else len(plan.actions)

    rows: list[ConnectionEnvelope] = []
    for source, target in connections(world, plan):
        current = delay.get(source)
        has_hold = any(isinstance(a, HoldDeparture) and a.leg_id == source for a in plan.actions)
        if current is None:
            rows.append(_unavailable(source, target, "NOT_RUN"))
        elif world.leg(source).planned_dep <= incident.decision_time:
            rows.append(_unavailable(source, target, "LEG_DEPARTED"))
        elif limit - current <= 0:
            rows.append(_unavailable(source, target, "HOLD_CAP"))
        elif not has_hold and extra_actions >= MAX_ACTIONS:
            rows.append(_unavailable(source, target, "MAX_ACTIONS"))
        else:
            probe = _Probe(engine, world, incident, plan, source, current, base, checkpoint)
            rows.append(_probe_connection(probe, source, target, limit - current, step))
            origins.update(r.origin.value for r in probe.cache.values())

    if len(origins) > 1:
        raise ValueError(f"mixed result origins in one envelope: {sorted(origins)}")
    return SafetyEnvelope(
        provenance=Provenance(
            origin=base.origin.value,
            snapshot_hash=content_hash(snapshot),
            engine_version=engine_version,
        ),
        connections=tuple(rows),
        plan_id=plan.id,
    )
