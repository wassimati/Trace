"""Analysis result contracts (Prevent / Recover).

Specifications: docs/implementation/FEATURE_SPECS.md.

Contract only: no engine computes these yet (ENG-*, AI-*, RES-* tickets). Every report carries
`origin` (v1 ResultOrigin) and the snapshot hash and engine version it was computed from, so a
stale report can be detected and a result can be reproduced.
"""

from __future__ import annotations

from enum import StrEnum
from typing import Annotated

from pydantic import Field

from app.domain.actions import RecoveryAction, RecoveryPlan
from app.domain.results import ResultOrigin, ScenarioDetail
from app.domain.v2.common import EntityId, Money, V2Model

__all__ = [
    "ActionAttribution",
    "ContrastiveExplanation",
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


class Vulnerability(V2Model):
    failure: FailureKind
    subject_id: EntityId
    cost_without_recovery: Money
    cost_after_recovery: Money
    critical_breaches_after_recovery: NonNeg
    time_to_survive_min: NonNeg | None = None
    time_to_recover_min: NonNeg | None = None
    best_plan_id: EntityId | None = None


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


class ConnectionEnvelope(V2Model):
    source_leg_id: EntityId
    target_leg_id: EntityId
    absorbable_delay_min: NonNeg
    binding_constraint: str = Field(min_length=1, max_length=40)


class SafetyEnvelope(V2Model):
    provenance: Provenance
    connections: tuple[ConnectionEnvelope, ...]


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


class ActionAttribution(V2Model):
    provenance: Provenance
    plan_id: EntityId
    method: str = Field(default="leave-one-out", max_length=40)
    contributions: tuple[ActionContribution, ...]
