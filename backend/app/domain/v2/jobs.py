"""Durable job contracts (docs/architecture/jobs-and-events.md, docs/adr/0005-durable-jobs.md)."""

from __future__ import annotations

from enum import StrEnum
from typing import Annotated, Any
from uuid import UUID

from pydantic import Field

from app.domain.v2.common import UtcDatetime, V2Model

IdempotencyKey = Annotated[str, Field(min_length=8, max_length=80, pattern=r"^[A-Za-z0-9_.:-]+$")]


class JobKind(StrEnum):
    SMOKE_ECHO = "smoke.echo"
    SNAPSHOT_COMPILE = "snapshot.compile"
    IMPORT_VALIDATE = "import.validate"
    ANALYSIS_RECOVER = "analysis.recover"
    ANALYSIS_RECOVER_AI = "analysis.recover_ai"
    ANALYSIS_N1_SCAN = "analysis.n1_scan"
    ANALYSIS_ROBUSTNESS = "analysis.robustness"
    ANALYSIS_SAFETY_ENVELOPE = "analysis.safety_envelope"
    AI_INTAKE = "ai.intake"


class JobQueue(StrEnum):
    CPU = "cpu"
    IO = "io"


QUEUE_OF: dict[JobKind, JobQueue] = {
    JobKind.SMOKE_ECHO: JobQueue.CPU,
    JobKind.SNAPSHOT_COMPILE: JobQueue.CPU,
    JobKind.IMPORT_VALIDATE: JobQueue.CPU,
    JobKind.ANALYSIS_RECOVER: JobQueue.CPU,
    JobKind.ANALYSIS_RECOVER_AI: JobQueue.CPU,
    JobKind.ANALYSIS_N1_SCAN: JobQueue.CPU,
    JobKind.ANALYSIS_ROBUSTNESS: JobQueue.CPU,
    JobKind.ANALYSIS_SAFETY_ENVELOPE: JobQueue.CPU,
    JobKind.AI_INTAKE: JobQueue.IO,
}


class JobStatus(StrEnum):
    QUEUED = "queued"
    RUNNING = "running"
    SUCCEEDED = "succeeded"
    FAILED = "failed"
    CANCELLED = "cancelled"


TERMINAL_JOB_STATUSES = frozenset({JobStatus.SUCCEEDED, JobStatus.FAILED, JobStatus.CANCELLED})


class JobRequest(V2Model):
    kind: JobKind
    payload: dict[str, Any] = Field(default_factory=dict)
    idempotency_key: IdempotencyKey
    """Unique per tenant: the same key returns the existing job (HTTP 200 instead of 202)."""
    max_attempts: Annotated[int, Field(ge=1, le=5, strict=True)] = 3


class JobView(V2Model):
    job_id: UUID
    tenant_id: UUID
    kind: JobKind
    queue: JobQueue
    status: JobStatus
    attempt: Annotated[int, Field(ge=0, strict=True)]
    max_attempts: Annotated[int, Field(ge=1, strict=True)]
    progress: Annotated[float, Field(ge=0, le=1)] = 0.0
    cancel_requested: bool = False
    created_at: UtcDatetime
    started_at: UtcDatetime | None = None
    finished_at: UtcDatetime | None = None
    error_code: str | None = None
    error_message: str | None = Field(default=None, max_length=300)
    result: dict[str, Any] | None = None
    last_event_seq: Annotated[int, Field(ge=0, strict=True)] = 0


class JobEventType(StrEnum):
    QUEUED = "QUEUED"
    STARTED = "STARTED"
    PROGRESS = "PROGRESS"
    RETRY_SCHEDULED = "RETRY_SCHEDULED"
    CANCEL_REQUESTED = "CANCEL_REQUESTED"
    SUCCEEDED = "SUCCEEDED"
    FAILED = "FAILED"
    CANCELLED = "CANCELLED"


class JobEvent(V2Model):
    job_id: UUID
    seq: Annotated[int, Field(ge=1, strict=True)]
    """Strictly increasing per job; SSE resumes with Last-Event-ID = seq."""
    type: JobEventType
    at: UtcDatetime
    progress: Annotated[float, Field(ge=0, le=1)] | None = None
    message: str = Field(default="", max_length=300)
