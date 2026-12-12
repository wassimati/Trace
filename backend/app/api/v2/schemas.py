"""Request/response envelopes for /api/v2 that are not domain contracts."""

from __future__ import annotations

from enum import StrEnum
from typing import Annotated, Any, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from app.domain.results import ScenarioDetail
from app.domain.v2.analysis import (
    ContrastiveExplanation,
    ParetoResult,
    ScenarioMetricsV2,
    SearchCoverage,
)
from app.domain.v2.common import EntityId, Money, Permission, UtcDatetime
from app.domain.v2.jobs import JobView


class V2Api(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Page[T](V2Api):
    items: list[T]
    next_cursor: str | None = None
    """Opaque cursor; absent on the last page. Lists are ordered by creation time, newest first."""


class CapabilityState(StrEnum):
    IMPLEMENTED = "IMPLEMENTED"
    NOT_IMPLEMENTED = "NOT_IMPLEMENTED"


class EndpointStatus(V2Api):
    method: str
    path: str
    status: CapabilityState
    ticket: str
    owner: str


class V2Health(V2Api):
    api_version: str = "2"
    enabled: bool
    endpoints: list[EndpointStatus]


class Me(V2Api):
    user_id: UUID
    display_name: str
    memberships: list[MembershipView]


class Organization(V2Api):
    org_id: UUID
    name: str = Field(min_length=1, max_length=120)
    created_at: UtcDatetime


class CreateOrganization(V2Api):
    name: str = Field(min_length=1, max_length=120)


class MembershipView(V2Api):
    membership_id: UUID
    org_id: UUID
    user_id: UUID
    permissions: list[Permission]
    site_ids: list[EntityId] | None = None
    approval_limit: Money | None = None
    display_name: str | None = Field(
        default=None,
        max_length=120,
        description="The member's name as their login provider gave it at their last sign-in "
        "(D-93). Null when unknown or empty. Read-only: never part of MembershipUpsert.",
    )


class MembershipUpsert(V2Api):
    user_id: UUID
    permissions: list[Permission]
    site_ids: list[EntityId] | None = None
    approval_limit: Money | None = None


class NetworkEntity(StrEnum):
    SITES = "sites"
    LANES = "lanes"
    VEHICLES = "vehicles"
    DRIVERS = "drivers"
    LEGS = "legs"
    SHIPMENTS = "shipments"


class NetworkRecord(V2Api):
    """One network record; `data` follows the matching WorldSnapshotV2 item schema."""

    id: EntityId
    entity: NetworkEntity
    data: dict[str, Any]
    version: Annotated[int, Field(ge=1)]
    """Optimistic concurrency: send it back in If-Match; a mismatch answers 409."""


class ImportView(V2Api):
    import_id: UUID
    job: JobView
    format: str = Field(pattern=r"^(csv|json)$")


class SnapshotSummary(V2Api):
    snapshot_uuid: UUID
    snapshot_id: EntityId
    revision: int
    content_hash: str
    active: bool
    created_at: UtcDatetime


class CompileSnapshot(V2Api):
    idempotency_key: str = Field(min_length=8, max_length=80)


class IncidentView(V2Api):
    incident_uuid: UUID
    draft: dict[str, Any]
    """An IncidentDraft (see components.IncidentDraft)."""
    created_at: UtcDatetime


class IntakeRequest(V2Api):
    text: str = Field(min_length=1, max_length=2000)
    snapshot_id: EntityId


class AnalysisKind(StrEnum):
    RECOVER = "recover"
    N1_SCAN = "n1_scan"
    ROBUSTNESS = "robustness"
    SAFETY_ENVELOPE = "safety_envelope"


class AnalysisMode(StrEnum):
    """D-91. `ai_assisted` (kind `recover` only): the deterministic plans plus AI-proposed
    plans, every one evaluated and ranked by the deterministic engine."""

    DETERMINISTIC = "deterministic"
    AI_ASSISTED = "ai_assisted"


class PlanRef(V2Api):
    """A plan already evaluated by a succeeded `recover` analysis (one of its scenarios)."""

    analysis_id: UUID
    plan_id: EntityId


class CreateAnalysis(V2Api):
    kind: AnalysisKind
    incident_uuid: UUID | None = None
    snapshot_hash: str
    idempotency_key: str = Field(min_length=8, max_length=80)
    mode: AnalysisMode = AnalysisMode.DETERMINISTIC
    """`ai_assisted` only for kind `recover` (422 otherwise). Without a model configured, or
    when the daily AI budget is spent, the analysis still runs and `job.result.ai.source` says
    that no model was used (D-91)."""
    plan: PlanRef | None = None
    """`safety_envelope` only (required there, 422 elsewhere): the candidate plan, from a
    succeeded `recover` analysis of the same incident on the same snapshot (D-89)."""


class AnalysisScenario(V2Api):
    scenario_id: EntityId
    plan_id: EntityId
    metrics: ScenarioMetricsV2
    feasible: bool
    source: str | None = None
    """Who proposed the plan: NO_ACTION, GREEDY, SEARCH (deterministic) or LLM (AI-proposed,
    then evaluated by the engine). Null only from servers before D-91."""


class AnalysisView(V2Api):
    analysis_id: UUID
    kind: AnalysisKind
    job: JobView
    snapshot_hash: str
    mode: AnalysisMode = AnalysisMode.DETERMINISTIC
    scenarios: list[AnalysisScenario] = []
    recommended_plan_id: EntityId | None = None
    pareto: ParetoResult | None = None
    coverage: SearchCoverage | None = None


class CopilotMessage(V2Api):
    analysis_id: UUID
    text: str = Field(min_length=1, max_length=2000)


AnswerSource = Literal[
    "live_model", "recorded_model", "rules", "rules_after_model_failure", "model_output_rejected"
]


class CopilotReply(V2Api):
    text: str
    evidence_ids: list[str] = []
    proposed_what_if: dict[str, Any] | None = None
    """A typed what-if the engine can evaluate; never applied without the operator."""
    grounded: bool = False
    """True only when every sentence cites engine results of this request and every figure in
    it appears in the cited results (`app.recovery.explain.check`). False for fixed answers to
    unsupported questions and whenever the check finds a problem (D-89)."""
    answer_source: AnswerSource | None = None
    """Who read the question (D-87): a deterministic fallback is never `live_model`. Same value
    as the `X-TRACE-AI-Source` header; null only from servers older than D-89."""


class AcknowledgeRequest(V2Api):
    """The link token, sent in the body (D-78): never in a URL path, so it stays out of access
    logs, proxies and `Referer`. The driver page reads it from the URL fragment (`/ack#...`)."""

    token: str = Field(min_length=1, max_length=100)


class Acknowledgement(V2Api):
    acknowledged: bool
    at: UtcDatetime


# --------------------------------------------------------------- TEN-08 acknowledgement links
# Acknowledgement = the recipient confirmed RECEIPT of the instruction. It does not prove the
# instruction was carried out.


class CreateAcknowledgementLinks(V2Api):
    driver_ids: list[EntityId] = Field(min_length=1, max_length=50)
    """Drivers of the approved decision; duplicates are refused (422)."""
    hours: int = Field(default=24, ge=1, le=72)
    """Link lifetime."""


class IssuedAcknowledgementLink(V2Api):
    link_id: UUID
    driver_id: EntityId
    token: str = Field(min_length=16, max_length=100)
    """Shown ONCE, in this response only (sent with Cache-Control: no-store). The server keeps
    only its SHA-256; it never appears in GET responses, logs, audit entries or metrics."""
    expires_at: UtcDatetime


class AcknowledgementLinks(V2Api):
    decision_id: UUID
    links: list[IssuedAcknowledgementLink]


class AcknowledgementLinkState(StrEnum):
    PENDING = "PENDING"
    ACKNOWLEDGED = "ACKNOWLEDGED"
    EXPIRED = "EXPIRED"
    REVOKED = "REVOKED"


class AcknowledgementLinkStatus(V2Api):
    """One link of a decision, without its token."""

    link_id: UUID
    driver_id: EntityId
    state: AcknowledgementLinkState
    created_at: UtcDatetime
    expires_at: UtcDatetime
    acknowledged_at: UtcDatetime | None = None
    revoked_at: UtcDatetime | None = None


Me.model_rebuild()


class MyPlanDetail(ScenarioDetail):
    """POST /analyses/{id}/my-plan (AI-11, D-94): the operator plan's ScenarioDetail, unchanged,
    plus the comparison with the analysis's recommended plan. A superset of ScenarioDetail: a
    client that reads only ScenarioDetail fields is unaffected (additive)."""

    comparison: ContrastiveExplanation
    """Why the recommended plan (`chosen_plan_id`) rather than the operator's
    (`alternative_plan_id`): engine metrics of both and grounded statements."""
    matches_plan_id: EntityId | None = None
    """When the operator's actions equal a plan the analysis already evaluated: that plan's
    id (its stored scenario is returned). Null for a new plan (id and source OPERATOR)."""
