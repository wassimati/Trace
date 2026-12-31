"""The frozen v1 `EnginePort` over a prepared WorldSnapshotV2 (ENG-05).

The deterministic recovery functions (`greedy_plan`, the bounded beam search `search_plans`,
`rank`) are written against EnginePort and a v1 `World`. ENG-01's `SnapshotWorld` provides the
attributes they read, so this adapter lets them run on a tenant snapshot unchanged: no second
search, ranking or scoring implementation.

Every evaluation is kept (`evaluations[plan_id]`) with its integer-money `ScenarioMetricsV2`,
provenance, unchecked loads and not-modelled notes, so the analysis result is reported from
those, never from the euro floats of the v1 detail.

Limits (documented in docs/architecture/analyses.md):

* The recovery functions rank v1 `SimulationResult`s. That detail exists only for EUR
  snapshots whose timeline ends by minute 2880 (frozen v1 contract). Otherwise the
  evaluation raises `DetailUnavailable`; nothing is truncated. Proposal: contracts/proposals/
  ENG-01-multi-day-detail.md (option B).
* Only `VEHICLE_BREAKDOWN` is modelled by the engine (other kinds: ENG-04).
"""

from __future__ import annotations

from collections.abc import Callable
from uuid import UUID

from app.domain.actions import NoAction, PlanSource, RecoveryPlan
from app.domain.incident import (
    DriverUnavailableIncident,
    Incident,
    LegDelayIncident,
    SiteDisruptionIncident,
    VehicleBreakdownIncident,
)
from app.domain.results import LegOption, SimulationResult, VehicleOption
from app.domain.v2.incident import IncidentDraft, IncidentKind
from app.domain.v2.snapshot import WorldSnapshotV2
from app.engine.cache_keys import EvaluationCache, evaluation_key
from app.engine.simulator import NO_ACTION_PLAN_ID
from app.engine.snapshot_engine import (
    V1_DETAIL_MAX_MINUTE,
    PreparedSnapshot,
    SnapshotEngine,
    SnapshotEvaluation,
)
from app.recovery.ports import EngineInputError

ENGINE_INCIDENT_KINDS = frozenset(IncidentKind)


class IncidentNotSupported(EngineInputError):
    """The incident cannot be evaluated by this engine version (kind, time or subject)."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code


class DetailUnavailable(EngineInputError):
    """The evaluation has no v1-shaped detail, which the recovery workflow needs."""


def engine_incident(
    draft: IncidentDraft, incident_uuid: UUID, snapshot: WorldSnapshotV2
) -> Incident:
    """The engine's incident for a stored IncidentDraft, or IncidentNotSupported.

    The decision is taken when the incident happens (`decision_time = at_min`). For a vehicle
    or driver, `expected_duration_min = None` means unavailable for the rest of the horizon.
    A leg delay or site disruption needs a duration (an unknown one is a robustness grid).
    """
    if draft.kind not in ENGINE_INCIDENT_KINDS:
        raise IncidentNotSupported(
            "INCIDENT_KIND_NOT_SUPPORTED", f"{draft.kind.value} incidents are not modelled"
        )
    if draft.snapshot_id != snapshot.snapshot_id:
        raise IncidentNotSupported(
            "INCIDENT_SNAPSHOT_MISMATCH",
            f"the incident was reported on snapshot {draft.snapshot_id}, "
            f"not {snapshot.snapshot_id}",
        )
    noun, ids = _SUBJECTS[draft.kind](snapshot)
    if draft.subject_id not in ids:
        raise IncidentNotSupported(
            "UNKNOWN_SUBJECT", f"{noun} {draft.subject_id} is not in snapshot {draft.snapshot_id}"
        )
    if draft.at_min >= snapshot.horizon_min:
        raise IncidentNotSupported(
            "INCIDENT_OUTSIDE_HORIZON",
            f"minute {draft.at_min} is outside the snapshot horizon ({snapshot.horizon_min})",
        )
    if draft.at_min > V1_DETAIL_MAX_MINUTE:
        raise IncidentNotSupported(
            "INCIDENT_TIME_NOT_SUPPORTED",
            f"incidents after minute {V1_DETAIL_MAX_MINUTE} (48 h) cannot be analysed until the "
            "multi-day result contract is agreed (contracts/proposals/ENG-01-multi-day-detail.md)",
        )
    common = {
        "id": f"INC-{incident_uuid.hex[:12]}",
        "at": draft.at_min,
        "decision_time": draft.at_min,
        "source_text": (draft.source_text or None) and draft.source_text[:1000],
    }
    minutes = draft.expected_duration_min
    if draft.kind == IncidentKind.VEHICLE_BREAKDOWN:
        return VehicleBreakdownIncident(
            target_vehicle_id=draft.subject_id, repair_min=minutes, **common
        )
    if draft.kind == IncidentKind.DRIVER_UNAVAILABLE:
        return DriverUnavailableIncident(
            target_driver_id=draft.subject_id, unavailable_min=minutes, **common
        )
    if minutes is None:
        raise IncidentNotSupported(
            "DURATION_REQUIRED",
            f"a {draft.kind.value} incident needs expected_duration_min; an unknown duration is "
            "analysed as a grid of durations, not guessed",
        )
    if draft.kind == IncidentKind.LEG_DELAY:
        leg = next(lg for lg in snapshot.legs if lg.id == draft.subject_id)
        if leg.planned_dep + leg.travel_min <= draft.at_min:
            raise IncidentNotSupported(
                "INCIDENT_AFTER_ARRIVAL",
                f"{leg.id} was planned to arrive before minute {draft.at_min}",
            )
        return LegDelayIncident(target_leg_id=draft.subject_id, delay_min=minutes, **common)
    return SiteDisruptionIncident(target_site_id=draft.subject_id, closed_min=minutes, **common)


_SUBJECTS = {
    IncidentKind.VEHICLE_BREAKDOWN: lambda s: ("vehicle", {v.id for v in s.vehicles}),
    IncidentKind.DRIVER_UNAVAILABLE: lambda s: ("driver", {d.id for d in s.drivers}),
    IncidentKind.LEG_DELAY: lambda s: ("leg", {lg.id for lg in s.legs}),
    IncidentKind.SITE_DISRUPTION: lambda s: ("site", {x.id for x in s.sites}),
}


class SnapshotEnginePort:
    """EnginePort on one prepared snapshot. The `world` argument the recovery functions pass
    is the prepared `SnapshotWorld` itself; evaluations always use `prepared`.

    `on_evaluation(count)` runs before each engine evaluation: the analysis handler uses it as
    its cancellation / timeout / lease checkpoint and to report progress.

    `cache` (ENG-02, optional) is a bounded in-process EvaluationCache keyed by
    app.engine.cache_keys.evaluation_key; a hit returns the identical frozen evaluation. `count`
    counts requested evaluations (cached or not) so budgets and results do not depend on the
    cache; `engine_runs` counts evaluations actually computed.

    `trace` lists every requested evaluation in call order as (plan hash, state hash): the
    replay record pins it with one digest (app.engine.replay).
    """

    def __init__(
        self,
        engine: SnapshotEngine,
        prepared: PreparedSnapshot,
        on_evaluation: Callable[[int], None] | None = None,
        cache: EvaluationCache | None = None,
    ) -> None:
        self.engine = engine
        self.prepared = prepared
        self.on_evaluation = on_evaluation
        self.cache = cache
        self.evaluations: dict[str, SnapshotEvaluation] = {}
        self.count = 0
        self.engine_runs = 0
        self.trace: list[tuple[str, str]] = []

    def _evaluate(self, incident: Incident, plan: RecoveryPlan | None) -> SimulationResult:
        if self.on_evaluation is not None:
            self.on_evaluation(self.count)
        self.count += 1
        if plan is None:
            plan = RecoveryPlan(
                id=NO_ACTION_PLAN_ID, source=PlanSource.NO_ACTION, actions=(NoAction(),)
            )
        key = evaluation_key(self.prepared, incident, plan, self.engine.engine)
        ev = self.cache.get(key) if self.cache is not None else None
        if ev is None:
            self.engine_runs += 1
            ev = self.engine.evaluate(self.prepared, incident, plan)
            if self.cache is not None:
                self.cache.put(key, ev)
        if ev.detail is None:
            raise DetailUnavailable(ev.detail_omitted or "no v1 detail for this snapshot")
        self.evaluations[ev.plan_id] = ev
        self.trace.append((key.plan_hash, ev.detail.state_hash))
        return ev.detail

    # EnginePort ---------------------------------------------------------------------------

    def impact(self, world, incident: Incident) -> SimulationResult:
        return self._evaluate(incident, None)

    def evaluate(self, world, incident: Incident, plan: RecoveryPlan) -> SimulationResult:
        return self._evaluate(incident, plan)

    def options_for_leg(self, world, leg_id: str) -> list[VehicleOption]:
        return self.engine.engine.options_for_leg(self.prepared.world, leg_id)

    def alternatives(self, world, shipment_id: str) -> list[LegOption]:
        return self.engine.engine.alternatives(self.prepared.world, shipment_id)
