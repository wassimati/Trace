"""Request/response envelopes for /api/v2 that are not domain contracts."""

from __future__ import annotations

from enum import StrEnum
from typing import Annotated, Any
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from app.domain.v2.analysis import ParetoResult, ScenarioMetricsV2, SearchCoverage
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


class CreateAnalysis(V2Api):
    kind: AnalysisKind
    incident_uuid: UUID | None = None
    snapshot_hash: str
    idempotency_key: str = Field(min_length=8, max_length=80)


class AnalysisScenario(V2Api):
    scenario_id: EntityId
    plan_id: EntityId
    metrics: ScenarioMetricsV2
    feasible: bool


class AnalysisView(V2Api):
    analysis_id: UUID
    kind: AnalysisKind
    job: JobView
    snapshot_hash: str
    scenarios: list[AnalysisScenario] = []
    recommended_plan_id: EntityId | None = None
    pareto: ParetoResult | None = None
    coverage: SearchCoverage | None = None


class CopilotMessage(V2Api):
    analysis_id: UUID
    text: str = Field(min_length=1, max_length=2000)


class CopilotReply(V2Api):
    text: str
    evidence_ids: list[str] = []
    proposed_what_if: dict[str, Any] | None = None
    """A typed what-if the engine can evaluate; never applied without the operator."""


class Acknowledgement(V2Api):
    acknowledged: bool
    at: UtcDatetime


# --------------------------------------------------------------- TEN-08 acknowledgement links
# Acknowledgement = the recipient confirmed RECEIPT of the instruction. It does not prove the
# instruction was carried out.


class AcknowledgeRequest(V2Api):
    """Body of the public POST /acknowledgements. The token travels in the body, never in a URL
    path or query (access logs, Referer); the driver page reads it from the URL fragment
    (`/ack#<token>`), which browsers never send to the server."""

    token: str = Field(min_length=16, max_length=100)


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
