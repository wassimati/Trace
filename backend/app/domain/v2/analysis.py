"""Analysis result contracts (Prevent / Recover).

Specifications: docs/implementation/FEATURE_SPECS.md.

Contract only: no engine computes these yet (ENG-*, AI-*, RES-* tickets). Every report carries
`origin` (v1 ResultOrigin) and the snapshot hash and engine version it was computed from, so a
stale report can be detected and a result can be reproduced.
"""

from __future__ import annotations

from enum import StrEnum
from typing import Annotated

from pydantic import Field, model_validator

from app.domain.actions import RecoveryAction, RecoveryPlan
from app.domain.results import ResultOrigin, ScenarioDetail
from app.domain.v2.common import EntityId, Money, V2Model

__all__ = [
    "ActionAttribution",
    "BindingConstraint",
    "ConnectionEnvelope",
    "ContrastiveExplanation",
    "EnvelopePoint",
    "EnvelopeStatus",
    "ParetoResult",
    "RecoveryAction",
    "RecoveryPlan",
    "RobustnessReport",
    "SafetyEnvelope",
    "ScenarioDetail",
    "ScenarioMetricsV2",
    "SearchCoverage",
    "VulnerabilityReport",
]

NonNeg = Annotated[int, Field(ge=0, strict=True)]
SnapshotHash = Annotated[str, Field(pattern=r"^sha256:[0-9a-f]{64}$")]


class Provenance(V2Model):
    origin: ResultOrigin
    snapshot_hash: SnapshotHash
    engine_version: str = Field(min_length=1, max_length=32)


class ScenarioMetricsV2(V2Model):
    objective: Money
    action_cost: Money
    penalty: Money
    on_time: NonNeg = 0
    late: NonNeg = 0
    unfulfilled: NonNeg = 0
    critical_breaches: NonNeg = 0
    hard_violations: NonNeg = 0
    total_late_min: NonNeg = 0
    min_slack_min: int | None = None
    """Smallest remaining slack on any connection of the plan (robustness proxy)."""
    action_count: NonNeg = 0


class SearchCoverage(V2Model):
    strategy: str = Field(min_length=1, max_length=40)
    evaluation_budget: NonNeg
    evaluations_used: NonNeg
    nodes_expanded: NonNeg = 0
    pruned: NonNeg = 0
    exhaustive: bool = False
    """True only when every plan in the action space was evaluated (a certificate)."""


class FailureKind(StrEnum):
    VEHICLE = "VEHICLE"
    DRIVER = "DRIVER"
    TRANSFER = "TRANSFER"
    SITE = "SITE"


class BindingConstraint(V2Model):
    """One constraint that bound a leg's timing in the engine evidence (FEATURE_SPECS §1.1,
    §1.2): the leg and the engine's own `binding_constraint` value for it (as in
    `LegTiming.binding_constraint`, e.g. TRANSFER_CUTOFF, INCIDENT_DRIVER)."""

    leg_id: EntityId
    constraint: str = Field(min_length=1, max_length=40)


class Vulnerability(V2Model):
    failure: FailureKind
    subject_id: EntityId
    cost_without_recovery: Money
    cost_after_recovery: Money
    critical_breaches_after_recovery: NonNeg
    time_to_survive_min: NonNeg | None = None
    time_to_recover_min: NonNeg | None = None
    best_plan_id: EntityId | None = None
    action_cost: Money | None = None
    """Action cost of the best evaluated recovery (`best_plan_id`), same meaning as
    `ScenarioMetricsV2.action_cost`. Null when no plan beat doing nothing or it was not
    computed; never an invented zero."""
    binding_constraints: tuple[BindingConstraint, ...] | None = None
    """Constraints binding in the best evaluated outcome (no action when no plan helped).
    Null = not computed; empty = computed and nothing binding."""
    coverage: SearchCoverage | None = None
    """Search coverage of this row's bounded recovery search (FEATURE_SPECS §1.1)."""

    @model_validator(mode="after")
    def _action_cost_needs_a_plan(self) -> Vulnerability:
        if self.action_cost is not None and self.best_plan_id is None:
            raise ValueError("action_cost is the cost of best_plan_id: no plan, no action cost")
        return self


class VulnerabilityReport(V2Model):
    provenance: Provenance
    failures: tuple[Vulnerability, ...]
    """Ordered by cost after recovery, worst first."""
    coverage: SearchCoverage


class RobustnessRow(V2Model):
    plan_id: EntityId
    costs: tuple[Money, ...]
    """One entry per grid value, same order as `grid_values`."""
    max_regret: Money


class RobustnessReport(V2Model):
    provenance: Provenance
    parameter: str = Field(min_length=1, max_length=60)
    grid_values: tuple[int, ...] = Field(min_length=1)
    rows: tuple[RobustnessRow, ...]
    minimax_regret_plan_id: EntityId | None = None


class ParetoResult(V2Model):
    provenance: Provenance
    objectives: tuple[str, ...] = Field(min_length=2)
    frontier: tuple[EntityId, ...]
    dominated: tuple[EntityId, ...] = ()
    tie_break: tuple[str, ...] = ()
    """Lexicographic order used to pick one plan from the frontier."""
    chosen_plan_id: EntityId | None = None


class EnvelopeStatus(StrEnum):
    """What a connection's envelope result means (FEATURE_SPECS §1.4)."""

    THRESHOLD = "THRESHOLD"
    """The outcome changes at `absorbable_delay_min` + `resolution_min`: an exact number."""
    LOWER_BOUND = "LOWER_BOUND"
    """No change anywhere in the tested range: absorbs AT LEAST `absorbable_delay_min`
    (= `tested_max_delay_min`). Not a threshold."""
    NON_MONOTONE = "NON_MONOTONE"
    """The outcome changes and changes back over the grid: no single number is valid; read
    `grid`."""
    UNAVAILABLE = "UNAVAILABLE"
    """Not probed or not verifiable (e.g. the inbound leg has departed): see `reason`."""


class EnvelopePoint(V2Model):
    """The plan's outcome with `delay_min` extra minutes on the inbound leg."""

    delay_min: NonNeg
    feasible: bool
    critical_breaches: NonNeg
    objective: Money


class ConnectionEnvelope(V2Model):
    source_leg_id: EntityId
    target_leg_id: EntityId
    status: EnvelopeStatus = EnvelopeStatus.THRESHOLD
    absorbable_delay_min: NonNeg | None = None
    """THRESHOLD: largest tested delay with an unchanged outcome. LOWER_BOUND: the tested
    maximum (absorbs at least this). Null for NON_MONOTONE and UNAVAILABLE."""
    binding_constraint: str | None = Field(default=None, min_length=1, max_length=40)
    """THRESHOLD only: what the first changed outcome broke."""
    tested_max_delay_min: NonNeg | None = None
    resolution_min: Annotated[int, Field(ge=1, strict=True)] | None = None
    grid: tuple[EnvelopePoint, ...] = ()
    """Coarse grid evaluated, ascending delay. Required for NON_MONOTONE."""
    first_changed: EnvelopePoint | None = None
    reason: str | None = Field(default=None, min_length=1, max_length=60)
    """UNAVAILABLE only: a short code, e.g. LEG_DEPARTED, MAX_ACTIONS, HOLD_CAP."""
    evaluations_used: NonNeg | None = None

    @model_validator(mode="after")
    def _status_is_consistent(self) -> ConnectionEnvelope:
        st, n = self.status, self.absorbable_delay_min
        if st == EnvelopeStatus.THRESHOLD and (n is None or self.binding_constraint is None):
            raise ValueError("THRESHOLD needs absorbable_delay_min and binding_constraint")
        if st == EnvelopeStatus.LOWER_BOUND:
            if n is None or self.tested_max_delay_min is None or n != self.tested_max_delay_min:
                raise ValueError("LOWER_BOUND: absorbable_delay_min = tested_max_delay_min")
            if self.binding_constraint is not None or self.first_changed is not None:
                raise ValueError("LOWER_BOUND: nothing changed, so nothing was binding")
        if st in (EnvelopeStatus.NON_MONOTONE, EnvelopeStatus.UNAVAILABLE) and n is not None:
            raise ValueError(f"{st.value} has no single number: absorbable_delay_min is null")
        if st == EnvelopeStatus.NON_MONOTONE and len(self.grid) < 3:
            raise ValueError("NON_MONOTONE must report the grid (at least 3 points)")
        if st == EnvelopeStatus.UNAVAILABLE and self.reason is None:
            raise ValueError("UNAVAILABLE needs a reason")
        if any(a.delay_min >= b.delay_min for a, b in zip(self.grid, self.grid[1:], strict=False)):
            raise ValueError("grid must be strictly ascending in delay_min")
        return self


class SafetyEnvelope(V2Model):
    provenance: Provenance
    connections: tuple[ConnectionEnvelope, ...]
    plan_id: EntityId | None = None
    """The plan the envelope was computed for (no action when null)."""


class MetricDelta(V2Model):
    metric: str = Field(min_length=1, max_length=40)
    chosen: int
    alternative: int


class ContrastiveExplanation(V2Model):
    provenance: Provenance
    chosen_plan_id: EntityId
    alternative_plan_id: EntityId
    deltas: tuple[MetricDelta, ...]
    decisive_differences: tuple[str, ...]
    evidence_ids: tuple[str, ...] = ()
    grounded: bool
    """True only when every statement was checked against the cited evidence."""


class ActionContribution(V2Model):
    action_index: NonNeg
    objective_delta: Money
    critical_breaches_delta: int
    required_for_feasibility: bool | None = None
    """True: without this action the plan breaks a hard constraint, so the action is required
    and the deltas describe a plan that is not allowed. False: the plan stays feasible without
    it (the deltas are its value as a recommendation). Null: not computed (servers before D-89).
    The plan itself is engine-verified feasible: attribution is refused for infeasible plans."""


class ActionAttribution(V2Model):
    provenance: Provenance
    plan_id: EntityId
    method: str = Field(default="leave-one-out", max_length=40)
    contributions: tuple[ActionContribution, ...]
