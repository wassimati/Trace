"""N-1 vulnerability scan on engine v1 through the v2 adapter. Ticket RES-02.

For each vehicle that carries cargo, break it down at its first use, let TRACE find the best
recovery it can within a fixed share of the budget, and rank the failures by what they still
cost *after* that recovery (docs/implementation/FEATURE_SPECS.md §1.1). Every number comes from
`engine.evaluate`; nothing is estimated.

Honest limits:
- "Cost after recovery" is the best *evaluated* plan, an upper bound on the true best recovery.
- Only vehicle failures: engine v1 has one incident type (VEHICLE_BREAKDOWN). Driver, transfer
  and site failures need new incident types in the engine first.
- No probabilities: every failure is treated as equally possible.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass

from app.domain.actions import NoAction, PlanSource
from app.domain.incident import VehicleBreakdownIncident
from app.domain.results import ShipmentStatus, SimulationResult
from app.domain.v2.adapter import snapshot_to_world, to_minor
from app.domain.v2.analysis import (
    FailureKind,
    Provenance,
    SearchCoverage,
    Vulnerability,
    VulnerabilityReport,
)
from app.domain.v2.common import Money
from app.domain.v2.snapshot import WorldSnapshotV2, content_hash
from app.domain.world import World
from app.recovery.ports import EnginePort
from app.recovery.scoring import Evaluated, make_plan, rank
from app.recovery.search import search_plans

STRATEGY = "n1-beam"
MIN_BUDGET_PER_FAILURE = 2
"""One no-action evaluation plus at least one recovery attempt."""

SearchFn = Callable[..., tuple[list[Evaluated], int]]


@dataclass(frozen=True)
class FailureTemplate:
    """How each resource fails: at its first use, for `outage_min` minutes (None = rest of day)."""

    outage_min: int | None


class BudgetTooSmall(ValueError):
    pass


def first_use(world: World, vehicle_id: str) -> int | None:
    """Planned loading start of the vehicle's first leg that carries cargo, or None."""
    starts = [
        leg.planned_dep - leg.load_min
        for leg in world.legs
        if leg.vehicle_id == vehicle_id and leg.shipment_ids
    ]
    return min(starts) if starts else None


def screen(world: World) -> list[tuple[str, int]]:
    """Vehicles worth scanning, with their failure time: those with downstream cargo."""
    found = [(v.id, first_use(world, v.id)) for v in world.vehicles]
    return sorted((vid, t) for vid, t in found if t is not None)


def time_to_survive(result: SimulationResult, failure_at: int) -> int | None:
    """Minutes from the failure to the first shipment-level breach under no action.

    A late shipment breaches at its deadline. A missed connection breaches at the outbound
    leg's loading start (its cutoff). A shipment left without a leg breaches at the event
    that cancelled it, else at the failure itself. None when nothing breaches.
    """
    load_start = {t.leg_id: t.load_start for t in result.leg_timings}
    event_t = {e.id: e.t for e in result.events}
    moments: list[int] = []
    for o in result.shipment_outcomes:
        if o.status == ShipmentStatus.DELIVERED_LATE:
            moments.append(o.deadline)
        elif o.status == ShipmentStatus.UNFULFILLED:
            cutoff = load_start.get(o.missed_connection_leg_id or "")
            if cutoff is not None:
                moments.append(cutoff)
            elif o.cause_event_id in event_t:
                moments.append(event_t[o.cause_event_id])
            else:
                moments.append(failure_at)
    return max(0, min(moments) - failure_at) if moments else None


def _eur(amount: float, what: str) -> Money:
    return Money(amount_minor=to_minor(amount, what), currency="EUR")


def _row(
    vehicle_id: str, no_action: SimulationResult, best: Evaluated | None, failure_at: int
) -> Vulnerability:
    after = best.result.metrics if best else no_action.metrics
    return Vulnerability(
        failure=FailureKind.VEHICLE,
        subject_id=vehicle_id,
        cost_without_recovery=_eur(no_action.metrics.objective_eur, "no-action objective"),
        cost_after_recovery=_eur(after.objective_eur, "objective after recovery"),
        critical_breaches_after_recovery=after.critical_breaches,
        time_to_survive_min=time_to_survive(no_action, failure_at),
        time_to_recover_min=None,  # definition pending a team decision (FEATURE_SPECS §1.1)
        best_plan_id=best.plan.id if best else None,
    )


def _rank_key(v: Vulnerability) -> tuple:
    """Worst first: cost after recovery, then critical breaches, cost without recovery, id."""
    return (
        -v.cost_after_recovery.amount_minor,
        -v.critical_breaches_after_recovery,
        -v.cost_without_recovery.amount_minor,
        v.subject_id,
    )


def scan(
    snapshot: WorldSnapshotV2,
    engine: EnginePort,
    *,
    engine_version: str,
    template: FailureTemplate,
    evaluation_budget: int,
    search: SearchFn = search_plans,
) -> VulnerabilityReport:
    """Rank single-vehicle failures by their cost after the best evaluated recovery.

    The budget is split evenly across the screened vehicles (FEATURE_SPECS: B_total / |R|) and
    is never exceeded: each failure spends one evaluation on "no action" and the rest on search.
    """
    world = snapshot_to_world(snapshot).world
    subjects = screen(world)
    share = evaluation_budget // len(subjects) if subjects else 0
    if subjects and share < MIN_BUDGET_PER_FAILURE:
        raise BudgetTooSmall(
            f"{evaluation_budget} evaluations for {len(subjects)} failures: "
            f"need at least {MIN_BUDGET_PER_FAILURE * len(subjects)}."
        )
    rows: list[Vulnerability] = []
    used = expanded = pruned = 0
    origins: set[str] = set()
    for vehicle_id, at in subjects:
        incident = VehicleBreakdownIncident(
            id=f"INC-N1-{vehicle_id}",
            target_vehicle_id=vehicle_id,
            at=at,
            repair_min=template.outage_min,
            decision_time=at,
        )
        no_action = engine.evaluate(world, incident, make_plan(PlanSource.NO_ACTION, (NoAction(),)))
        stats: dict[str, int] = {}
        found, spent = search(engine, world, incident, max_simulations=share - 1, stats=stats)
        used += 1 + spent
        expanded += stats.get("nodes_expanded", 0)
        pruned += stats.get("pruned", 0)
        origins.add(no_action.origin.value)
        origins.update(e.result.origin.value for e in found)
        # Doing nothing is itself a recovery option: a plan only counts if it does better.
        best = next(iter(rank(found)), None)
        if best and best.result.metrics.objective_eur >= no_action.metrics.objective_eur:
            best = None
        rows.append(_row(vehicle_id, no_action, best, at))

    if len(origins) > 1:
        raise ValueError(f"mixed result origins in one scan: {sorted(origins)}")
    origin = next(iter(origins), "ENGINE")
    return VulnerabilityReport(
        provenance=Provenance(
            origin=origin, snapshot_hash=content_hash(snapshot), engine_version=engine_version
        ),
        failures=tuple(sorted(rows, key=_rank_key)),
        coverage=SearchCoverage(
            strategy=STRATEGY,
            evaluation_budget=evaluation_budget,
            evaluations_used=used,
            nodes_expanded=expanded,
            pruned=pruned,
            exhaustive=False,
        ),
    )
