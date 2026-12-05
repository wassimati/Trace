"""Decision approval and the append-only decision record."""

from __future__ import annotations

from enum import StrEnum
from typing import Annotated
from uuid import UUID

from pydantic import Field

from app.domain.v2.analysis import SnapshotHash
from app.domain.v2.common import EntityId, Money, UtcDatetime, V2Model
from app.domain.v2.jobs import IdempotencyKey


class DecisionApprovalRequest(V2Model):
    analysis_id: UUID
    plan_id: EntityId
    base_snapshot_hash: SnapshotHash
    """The snapshot the operator looked at. If the active snapshot changed, approval fails
    with 409 STALE_SNAPSHOT and the plan must be re-evaluated."""
    expected_objective: Money
    """Cost shown to the operator; re-checked against the fresh evaluation."""
    comment: str = Field(default="", max_length=500)
    idempotency_key: IdempotencyKey


class DecisionStatus(StrEnum):
    APPROVED = "APPROVED"
    INVALIDATED = "INVALIDATED"
    EXECUTED = "EXECUTED"


class DecisionRecord(V2Model):
    decision_id: UUID
    tenant_id: UUID
    analysis_id: UUID
    plan_id: EntityId
    snapshot_hash: SnapshotHash
    engine_version: str
    objective: Money
    status: DecisionStatus
    approved_by: UUID
    approved_at: UtcDatetime
    comment: str = ""
    sequence: Annotated[int, Field(ge=1, strict=True)]
    previous_record_hash: str | None = None
    record_hash: str
    """sha256 chain over the tenant's records: tamper-evident, not tamper-proof."""
