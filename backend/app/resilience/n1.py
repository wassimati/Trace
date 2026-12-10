"""N-1 vulnerability scan on engine v1 through the v2 adapter. Ticket RES-02.

For each vehicle and each driver that carries cargo, take it out of service at its first use,
let TRACE find the best recovery it can within a fixed share of the budget, and rank the
failures by what they still cost *after* that recovery (docs/implementation/FEATURE_SPECS.md
§1.1). Every number comes from `engine.evaluate`; nothing is estimated.

Honest limits:
- "Cost after recovery" is the best *evaluated* plan, an upper bound on the true best recovery.
- Vehicles (VEHICLE_BREAKDOWN) and drivers (DRIVER_UNAVAILABLE). Transfer and site failures are
  not scanned yet.
- No probabilities: every failure is treated as equally possible.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass

from app.domain.actions import NoAction, PlanSource
from app.domain.incident import DriverUnavailableIncident, Incident, VehicleBreakdownIncident
from app.domain.results import ShipmentStatus, SimulationResult
from app.domain.v2.adapter import snapshot_to_world, to_minor
from app.domain.v2.analysis import (
    BindingConstraint,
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


DEMO_TEMPLATE = FailureTemplate(outage_min=90)
"""The named template the job uses: the demo's repair time, 90 min."""


class BudgetTooSmall(ValueError):
    pass


@dataclass(frozen=True)
class Subject:
    kind: FailureKind
    id: str
    first_use: int


def first_use(world: World, *, vehicle_id: str | None = None, driver_id: str | None = None):
    """Planned loading start of the resource's first leg that carries cargo, or None."""
    starts = [
        leg.planned_dep - leg.load_min
        for leg in world.legs
        if leg.shipment_ids
        and (vehicle_id is None or leg.vehicle_id == vehicle_id)
        and (driver_id is None or leg.driver_id == driver_id)
    ]
    return min(starts) if starts else None


def screen(world: World) -> list[Subject]:
    """Resources worth scanning, with their failure time: those with downstream cargo."""
    out: list[Subject] = []
    for v in world.vehicles:
        if (t := first_use(world, vehicle_id=v.id)) is not None:
            out.append(Subject(FailureKind.VEHICLE, v.id, t))
    for d in world.drivers:
        if (t := first_use(world, driver_id=d.id)) is not None:
            out.append(Subject(FailureKind.DRIVER, d.id, t))
    return sorted(out, key=lambda s: (s.kind.value, s.id))


def incident_for(subject: Subject, template: FailureTemplate) -> Incident:
    at = subject.first_use
    if subject.kind == FailureKind.VEHICLE:
        return VehicleBreakdownIncident(
            id=f"INC-N1-{subject.id}",
            target_vehicle_id=subject.id,
            at=at,
            repair_min=template.outage_min,
            decision_time=at,
        )
    return DriverUnavailableIncident(
        id=f"INC-N1-{subject.id}",
        target_driver_id=subject.id,
        at=at,
        unavailable_min=template.outage_min,
        decision_time=at,
    )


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


def binding_constraints(result: SimulationResult) -> tuple[BindingConstraint, ...]:
    """The engine's own binding constraint of every leg it had to start late."""
    return tuple(
        BindingConstraint(leg_id=t.leg_id, constraint=t.binding_constraint)
        for t in sorted(result.leg_timings, key=lambda t: t.leg_id)
        if t.binding_constraint
    )


def _eur(amount: float, what: str) -> Money:
    return Money(amount_minor=to_minor(amount, what), currency="EUR")


def _row(
    subject: Subject,
    no_action: SimulationResult,
    best: Evaluated | None,
    coverage: SearchCoverage,
) -> Vulnerability:
    outcome = best.result if best else no_action
    return Vulnerability(
        failure=subject.kind,
        subject_id=subject.id,
        cost_without_recovery=_eur(no_action.metrics.objective_eur, "no-action objective"),
        cost_after_recovery=_eur(outcome.metrics.objective_eur, "objective after recovery"),
        critical_breaches_after_recovery=outcome.metrics.critical_breaches,
        time_to_survive_min=time_to_survive(no_action, subject.first_use),
        time_to_recover_min=None,  # definition pending a team decision (FEATURE_SPECS §1.1)
        best_plan_id=best.plan.id if best else None,
        action_cost=_eur(best.result.metrics.action_cost_eur, "action cost") if best else None,
        binding_constraints=binding_constraints(outcome),
        coverage=coverage,
    )


def _rank_key(v: Vulnerability) -> tuple:
    """Worst first: cost after recovery, then critical breaches, cost without recovery, id."""
    return (
        -v.cost_after_recovery.amount_minor,
        -v.critical_breaches_after_recovery,
        -v.cost_without_recovery.amount_minor,
        v.failure.value,
        v.subject_id,
    )


class BudgetExhausted(RuntimeError):
    pass


class CheckedEngine:
    """EnginePort wrapper: calls `checkpoint()` before every evaluation (job cancellation),
    counts evaluations in `calls` and refuses one beyond `limit`."""

    def __init__(
        self, engine: EnginePort, checkpoint: Callable[[], None], limit: int | None = None
    ) -> None:
        self._engine = engine
        self._checkpoint = checkpoint
        self._limit = limit
        self.calls = 0

    def evaluate(self, *args, **kwargs):
        if self._limit is not None and self.calls >= self._limit:
            raise BudgetExhausted(f"more than {self._limit} evaluations")
        self._checkpoint()
        self.calls += 1
        return self._engine.evaluate(*args, **kwargs)

    def __getattr__(self, name):
        return getattr(self._engine, name)


def scan(
    snapshot: WorldSnapshotV2,
    engine: EnginePort,
    *,
    engine_version: str,
    template: FailureTemplate,
    evaluation_budget: int,
    search: SearchFn = search_plans,
    checkpoint: Callable[[], None] = lambda: None,
    progress: Callable[[float, str], None] = lambda fraction, note: None,
) -> VulnerabilityReport:
    """Rank single-resource failures by their cost after the best evaluated recovery.

    The budget is split evenly across the screened resources (FEATURE_SPECS: B_total / |R|) and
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
    checked = CheckedEngine(engine, checkpoint)
    rows: list[Vulnerability] = []
    used = expanded = pruned = 0
    origins: set[str] = set()
    for i, subject in enumerate(subjects):
        incident = incident_for(subject, template)
        no_action = checked.evaluate(
            world, incident, make_plan(PlanSource.NO_ACTION, (NoAction(),))
        )
        stats: dict[str, int] = {}
        found, spent = search(checked, world, incident, max_simulations=share - 1, stats=stats)
        used += 1 + spent
        expanded += stats.get("nodes_expanded", 0)
        pruned += stats.get("pruned", 0)
        origins.add(no_action.origin.value)
        origins.update(e.result.origin.value for e in found)
        # Doing nothing is itself a recovery option: a plan only counts if it does better.
        best = next(iter(rank(found)), None)
        if best and best.result.metrics.objective_eur >= no_action.metrics.objective_eur:
            best = None
        coverage = SearchCoverage(
            strategy=STRATEGY,
            evaluation_budget=share,
            evaluations_used=1 + spent,
            nodes_expanded=stats.get("nodes_expanded", 0),
            pruned=stats.get("pruned", 0),
            exhaustive=False,
        )
        rows.append(_row(subject, no_action, best, coverage))
        progress((i + 1) / (len(subjects) + 1), f"{subject.kind.value} {subject.id}")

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
