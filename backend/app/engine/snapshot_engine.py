"""Evaluate recovery plans directly on a WorldSnapshotV2. ENG-01.

    prepared = SnapshotEngine().prepare(snapshot)      # validate once, compile once
    evaluation = engine.evaluate(prepared, incident, plan)
    evaluation.metrics.objective.amount_minor          # integer, snapshot currency

The scheduling, validation and causal rules are the v1 engine's (`DeterministicEngine._run`);
nothing is re-implemented. What differs from evaluating the v1 projection:

* time: the whole snapshot horizon (up to 14 days); the incident may fall anywhere before it;
* money: integer minor units of the snapshot currency (`MinorTariff`), never binary floats;
* capacity: kg and m³ are enforced where the vehicle limit and every load value are known;
* provenance: every evaluation carries the snapshot content hash and the engine version;
* honesty: v2 fields the engine does not model are listed in `not_modelled`, and loads whose
  kg/m³ could not be checked are listed in `unchecked`.

`detail` is the v1-shaped SimulationResult (timings, events, causal paths) for the UI and
explanations. The frozen v1 result contract caps minutes at 2880 and names money in euros, so
`detail` is produced only for EUR snapshots whose timeline ends within 48 h; otherwise it is
None and `detail_omitted` says why. `metrics` is always produced and is the authoritative
figure; detail euros are display values derived from the same integers.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from app.domain.actions import NoAction, PlanSource, RecoveryPlan
from app.domain.events import SimulationEventType
from app.domain.incident import Incident
from app.domain.results import (
    ConstraintViolation,
    ResultOrigin,
    ShipmentStatus,
    SimulationResult,
)
from app.domain.v2.analysis import Provenance, ScenarioMetricsV2
from app.domain.v2.common import Money
from app.domain.v2.integrations import ImportValidationReport
from app.domain.v2.snapshot import WorldSnapshotV2
from app.domain.v2.validation import validate_snapshot
from app.domain.world import Priority
from app.engine.memo import ResultMemo
from app.engine.simulator import ENGINE_VERSION, NO_ACTION_PLAN_ID, DeterministicEngine, _unique
from app.engine.snapshot_input import SnapshotWorld
from app.engine.validator import DIMENSIONS
from app.recovery.ports import EngineInputError

V1_DETAIL_MAX_MINUTE = 2880
"""Largest minute the frozen v1 result contract (app.domain.world.Minute) can carry."""


class SnapshotInvalid(EngineInputError):
    """The snapshot has validation errors; the engine never evaluates an invalid snapshot."""

    def __init__(self, report: ImportValidationReport) -> None:
        codes = sorted({i.code for i in report.issues if i.severity == "ERROR"})
        super().__init__(f"snapshot has {report.errors} validation error(s): {', '.join(codes)}")
        self.report = report


@dataclass(frozen=True)
class PreparedSnapshot:
    world: SnapshotWorld
    not_modelled: tuple[str, ...]
    memo: ResultMemo = field(default_factory=ResultMemo, compare=False, repr=False)
    """Identical result parts shared between this snapshot's evaluations (ENG-03)."""

    @property
    def snapshot_hash(self) -> str:
        return self.world.snapshot_hash


@dataclass(frozen=True)
class SnapshotEvaluation:
    provenance: Provenance
    plan_id: str
    source: PlanSource
    feasible: bool
    metrics: ScenarioMetricsV2
    violations: tuple[ConstraintViolation, ...]
    unchecked: tuple[str, ...]
    """Loads whose kg/m³ could not be checked because a value is missing."""
    not_modelled: tuple[str, ...]
    """Snapshot details present in the input that this engine version ignores."""
    detail: SimulationResult | None
    detail_omitted: str | None = None


def _not_modelled(s: WorldSnapshotV2) -> tuple[str, ...]:
    notes = []
    if any(d.driving_rules is not None for d in s.drivers):
        notes.append("driver driving-time rules")
    if any(sh.temperature is not None for sh in s.shipments):
        notes.append(
            "shipment temperature ranges (vehicles declare no range; only requires_reefer "
            "is checked)"
        )
    if any(site.open_min > 0 or site.close_min < s.horizon_min for site in s.sites):
        notes.append("site opening hours")
    if any(v.cost_per_km_minor for v in s.vehicles):
        notes.append("per-vehicle cost per km (deadhead uses costs.deadhead_per_km)")
    return tuple(notes)


class SnapshotEngine:
    """Pure, like the v1 engine: no I/O, clock or randomness; inputs are never mutated."""

    def __init__(self, engine: DeterministicEngine | None = None, *, memo: bool = True) -> None:
        """`memo=False` builds every result part anew (the reference path, for A/B tests)."""
        self.engine = engine or DeterministicEngine()
        self.memo = memo

    def prepare(self, snapshot: WorldSnapshotV2) -> PreparedSnapshot:
        report = validate_snapshot(snapshot)
        if not report.valid:
            raise SnapshotInvalid(report)
        return PreparedSnapshot(SnapshotWorld.of(snapshot), _not_modelled(snapshot))

    def impact(self, prepared: PreparedSnapshot, incident: Incident) -> SnapshotEvaluation:
        plan = RecoveryPlan(
            id=NO_ACTION_PLAN_ID, source=PlanSource.NO_ACTION, actions=(NoAction(),)
        )
        return self.evaluate(prepared, incident, plan)

    def evaluate(
        self, prepared: PreparedSnapshot, incident: Incident, plan: RecoveryPlan
    ) -> SnapshotEvaluation:
        world = prepared.world
        run = self.engine._run(world, incident, plan)
        tariff = world.tariff
        violations = tuple(_unique(run.state.violations))
        action_cost = tariff.settle(run.state.action_cost)
        penalty = sum((o.penalty for o in run.outcomes), 0)
        status = [o.fields["status"] for o in run.outcomes]
        slacks = [
            r.detail["slack_min"]
            for r in run.log.raw.values()
            if r.type == SimulationEventType.TRANSFER_READY
        ]

        def money(minor: int) -> Money:
            return Money(amount_minor=minor, currency=world.currency)

        metrics = ScenarioMetricsV2(
            objective=money(action_cost + penalty),
            action_cost=money(action_cost),
            penalty=money(penalty),
            on_time=status.count(ShipmentStatus.DELIVERED_ON_TIME),
            late=status.count(ShipmentStatus.DELIVERED_LATE),
            unfulfilled=status.count(ShipmentStatus.UNFULFILLED),
            critical_breaches=sum(
                o.fields["priority"] == Priority.CRITICAL
                and o.fields["status"] != ShipmentStatus.DELIVERED_ON_TIME
                for o in run.outcomes
            ),
            hard_violations=len(violations),
            total_late_min=sum(o.fields.get("late_min", 0) for o in run.outcomes),
            min_slack_min=min(slacks) if slacks else None,
            action_count=sum(not isinstance(a, NoAction) for a in plan.actions),
        )

        detail, omitted = None, None
        last = _last_minute(world, run)
        if world.currency != "EUR":
            omitted = f"the v1 result shape is in EUR; this snapshot uses {world.currency}"
        elif last > V1_DETAIL_MAX_MINUTE:
            omitted = (
                f"timeline reaches minute {last}; the v1 result contract stops at "
                f"{V1_DETAIL_MAX_MINUTE} (48 h)"
            )
        else:
            detail = self.engine._result(
                world,
                incident,
                plan,
                run,
                identity=[world.snapshot_hash],
                to_eur=lambda minor: minor / 100,
                memo=prepared.memo if self.memo else None,
            )

        return SnapshotEvaluation(
            provenance=Provenance(
                origin=ResultOrigin.ENGINE,
                snapshot_hash=world.snapshot_hash,
                engine_version=ENGINE_VERSION,
            ),
            plan_id=plan.id,
            source=plan.source,
            feasible=not violations,
            metrics=metrics,
            violations=violations,
            unchecked=_unchecked(world, run),
            not_modelled=prepared.not_modelled,
            detail=detail,
            detail_omitted=omitted,
        )


def _last_minute(world: SnapshotWorld, run) -> int:
    times = [r.t for r in run.log.raw.values()]
    for item in run.schedule:
        times += [t for t in (item.load_start, item.unload_end) if t is not None]
        times.append(item.leg.planned_unload_end)
    times += [lg.planned_unload_end for lg in world.legs]
    times += [s.deadline for s in world.shipments]
    return max(times, default=0)


def _unchecked(world: SnapshotWorld, run) -> tuple[str, ...]:
    notes = []
    for leg in sorted(run.state.legs.values(), key=lambda x: x.id):
        vehicle = world.vehicle(leg.vehicle_id)
        for limit_attr, value_attr, unit in DIMENSIONS:
            if getattr(vehicle, limit_attr) is None:
                continue
            missing = sorted(
                sid for sid in leg.shipment_ids if getattr(world.shipment(sid), value_attr) is None
            )
            if missing:
                notes.append(
                    f"{leg.id}: {unit} not checked on {vehicle.id} "
                    f"(no {unit} for {', '.join(missing)})"
                )
    return tuple(notes)
