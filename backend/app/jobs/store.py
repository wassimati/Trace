"""Job store: enqueue (idempotent per tenant), claim (SKIP LOCKED lease), heartbeat, progress,
complete/fail with fencing, cooperative cancellation, orphan recovery, ordered events."""

from __future__ import annotations

import json
from dataclasses import dataclass
from typing import Any
from uuid import UUID

from sqlalchemy import Engine, text

from app.domain.v2.jobs import (
    QUEUE_OF,
    JobEvent,
    JobQueue,
    JobRequest,
    JobStatus,
    JobView,
)
from app.platform.db import system_tx, tenant_tx
from app.platform.errors import LeaseLost
from app.platform.ids import new_id

_VIEW_COLUMNS = (
    "id, tenant_id, kind, queue, status, attempt, max_attempts, progress, cancel_requested,"
    " created_at, started_at, finished_at, error_code, error_message, result, last_event_seq"
)


@dataclass(frozen=True)
class Claim:
    job_id: UUID
    tenant_id: UUID
    kind: str
    payload: dict[str, Any]
    attempt: int
    fencing_token: int


def _view(row) -> JobView:
    return JobView(
        job_id=row.id,
        tenant_id=row.tenant_id,
        kind=row.kind,
        queue=row.queue,
        status=row.status,
        attempt=row.attempt,
        max_attempts=row.max_attempts,
        progress=float(row.progress),
        cancel_requested=row.cancel_requested,
        created_at=row.created_at,
        started_at=row.started_at,
        finished_at=row.finished_at,
        error_code=row.error_code,
        error_message=row.error_message,
        result=row.result,
        last_event_seq=row.last_event_seq,
    )


class JobStore:
    def __init__(self, engine: Engine) -> None:
        self.engine = engine

    # ------------------------------------------------------------- tenant-facing API

    def enqueue(self, tenant_id: UUID, request: JobRequest) -> tuple[JobView, bool]:
        """Returns (job, created). The same idempotency key in the same tenant returns the
        existing job; in another tenant it is an unrelated key."""
        with tenant_tx(self.engine, tenant_id) as conn:
            row = conn.execute(
                text(
                    "INSERT INTO jobs (id, tenant_id, kind, queue, payload, idempotency_key,"
                    " max_attempts, last_event_seq) VALUES (:id, :t, :k, :q, CAST(:p AS jsonb),"
                    " :key, :m, 1) ON CONFLICT (tenant_id, idempotency_key) DO NOTHING"
                    f" RETURNING {_VIEW_COLUMNS}"
                ),
                {
                    "id": new_id(),
                    "t": tenant_id,
                    "k": request.kind.value,
                    "q": QUEUE_OF[request.kind].value,
                    "p": json.dumps(request.payload),
                    "key": request.idempotency_key,
                    "m": request.max_attempts,
                },
            ).first()
            if row is None:
                existing = conn.execute(
                    text(f"SELECT {_VIEW_COLUMNS} FROM jobs WHERE idempotency_key = :key"),
                    {"key": request.idempotency_key},
                ).one()
                return _view(existing), False
            conn.execute(
                text(
                    "INSERT INTO job_events (job_id, tenant_id, seq, type) "
                    "VALUES (:j, :t, 1, 'QUEUED')"
                ),
                {"j": row.id, "t": tenant_id},
            )
            return _view(row), True

    def get(self, tenant_id: UUID, job_id: UUID) -> JobView | None:
        with tenant_tx(self.engine, tenant_id) as conn:
            row = conn.execute(
                text(f"SELECT {_VIEW_COLUMNS} FROM jobs WHERE id = :j"), {"j": job_id}
            ).first()
        return _view(row) if row else None

    def events(self, tenant_id: UUID, job_id: UUID, after_seq: int = 0) -> list[JobEvent] | None:
        with tenant_tx(self.engine, tenant_id) as conn:
            if (
                conn.execute(text("SELECT 1 FROM jobs WHERE id = :j"), {"j": job_id}).first()
                is None
            ):
                return None
            rows = conn.execute(
                text(
                    "SELECT job_id, seq, type, at, progress, message FROM job_events"
                    " WHERE job_id = :j AND seq > :s ORDER BY seq"
                ),
                {"j": job_id, "s": after_seq},
            ).all()
        return [
            JobEvent(
                job_id=r.job_id,
                seq=r.seq,
                type=r.type,
                at=r.at,
                progress=r.progress,
                message=r.message,
            )
            for r in rows
        ]

    def request_cancel(self, tenant_id: UUID, job_id: UUID) -> JobView | None:
        """Queued jobs are cancelled at once; running jobs stop at their next progress call."""
        with tenant_tx(self.engine, tenant_id) as conn:
            row = conn.execute(
                text("SELECT status, last_event_seq FROM jobs WHERE id = :j FOR UPDATE"),
                {"j": job_id},
            ).first()
            if row is None:
                return None
            if row.status == JobStatus.QUEUED:
                self._event(conn, tenant_id, job_id, row.last_event_seq + 1, "CANCELLED", None, "")
                conn.execute(
                    text(
                        "UPDATE jobs SET status = 'cancelled', cancel_requested = true,"
                        " finished_at = now(), last_event_seq = last_event_seq + 1 WHERE id = :j"
                    ),
                    {"j": job_id},
                )
            elif row.status == JobStatus.RUNNING:
                self._event(
                    conn, tenant_id, job_id, row.last_event_seq + 1, "CANCEL_REQUESTED", None, ""
                )
                conn.execute(
                    text(
                        "UPDATE jobs SET cancel_requested = true,"
                        " last_event_seq = last_event_seq + 1 WHERE id = :j"
                    ),
                    {"j": job_id},
                )
        return self.get(tenant_id, job_id)

    # ------------------------------------------------------------- worker-facing API

    def claim(self, queue: JobQueue, worker: str, lease_seconds: int = 30) -> Claim | None:
        with system_tx(self.engine) as conn:
            row = conn.execute(
                text("SELECT * FROM trace_claim_job(:q, :w, :l)"),
                {"q": queue.value, "w": worker, "l": lease_seconds},
            ).first()
        if row is None:
            return None
        return Claim(
            row.job_id, row.tenant_id, row.kind, row.payload, row.attempt, row.fencing_token
        )

    def requeue_expired(self) -> int:
        with system_tx(self.engine) as conn:
            return conn.execute(text("SELECT trace_requeue_expired()")).scalar_one()

    def heartbeat(self, claim: Claim, lease_seconds: int = 30) -> bool:
        """Extends the lease. Returns False when cancellation was requested."""
        with tenant_tx(self.engine, claim.tenant_id) as conn:
            row = self._owned(conn, claim)
            conn.execute(
                text(
                    "UPDATE jobs SET lease_expires_at = now() + make_interval(secs => :l)"
                    " WHERE id = :j"
                ),
                {"l": lease_seconds, "j": claim.job_id},
            )
            return not row.cancel_requested

    def progress(self, claim: Claim, fraction: float, message: str = "") -> bool:
        """Records progress; returns False when cancellation was requested (cooperative)."""
        with tenant_tx(self.engine, claim.tenant_id) as conn:
            row = self._owned(conn, claim)
            seq = row.last_event_seq + 1
            self._event(conn, claim.tenant_id, claim.job_id, seq, "PROGRESS", fraction, message)
            conn.execute(
                text("UPDATE jobs SET progress = :p, last_event_seq = :s WHERE id = :j"),
                {"p": fraction, "s": seq, "j": claim.job_id},
            )
            return not row.cancel_requested

    def succeed(self, claim: Claim, result: dict[str, Any]) -> None:
        with tenant_tx(self.engine, claim.tenant_id) as conn:
            row = self._owned(conn, claim)
            seq = row.last_event_seq + 1
            self._event(conn, claim.tenant_id, claim.job_id, seq, "SUCCEEDED", 1.0, "")
            conn.execute(
                text(
                    "UPDATE jobs SET status = 'succeeded', progress = 1, result = CAST(:r AS jsonb),"  # noqa: E501
                    " finished_at = now(), lease_owner = NULL, lease_expires_at = NULL,"
                    " last_event_seq = :s WHERE id = :j"
                ),
                {"r": json.dumps(result), "s": seq, "j": claim.job_id},
            )
            conn.execute(  # transactional outbox: published by a separate relay (PLT ticket)
                text(
                    "INSERT INTO outbox (tenant_id, topic, payload)"
                    " VALUES (:t, 'job.completed', CAST(:p AS jsonb))"
                ),
                {
                    "t": claim.tenant_id,
                    "p": json.dumps({"job_id": str(claim.job_id), "kind": claim.kind}),
                },
            )

    def cancelled(self, claim: Claim) -> None:
        self._finish(claim, "cancelled", "CANCELLED", None, None)

    def fail(self, claim: Claim, code: str, message: str, *, retryable: bool) -> None:
        with tenant_tx(self.engine, claim.tenant_id) as conn:
            row = self._owned(conn, claim)
            seq = row.last_event_seq + 1
            if retryable and claim.attempt < row.max_attempts:
                self._event(conn, claim.tenant_id, claim.job_id, seq, "RETRY_SCHEDULED", None, code)
                conn.execute(
                    text(
                        "UPDATE jobs SET status = 'queued', lease_owner = NULL,"
                        " lease_expires_at = NULL, error_code = :c, error_message = :m,"
                        " run_after = now() + make_interval(secs => :b), last_event_seq = :s"
                        " WHERE id = :j"
                    ),
                    {
                        "c": code,
                        "m": message[:300],
                        "b": 2**claim.attempt,
                        "s": seq,
                        "j": claim.job_id,
                    },
                )
                return
        self._finish(claim, "failed", "FAILED", code, message)

    # ------------------------------------------------------------- internals

    def _finish(self, claim: Claim, status: str, event: str, code: str | None, msg: str | None):
        with tenant_tx(self.engine, claim.tenant_id) as conn:
            row = self._owned(conn, claim)
            seq = row.last_event_seq + 1
            self._event(conn, claim.tenant_id, claim.job_id, seq, event, None, (msg or "")[:300])
            conn.execute(
                text(
                    "UPDATE jobs SET status = :st, finished_at = now(), lease_owner = NULL,"
                    " lease_expires_at = NULL, error_code = :c, error_message = :m,"
                    " last_event_seq = :s WHERE id = :j"
                ),
                {
                    "st": status,
                    "c": code,
                    "m": (msg or None) and msg[:300],
                    "s": seq,
                    "j": claim.job_id,
                },
            )

    @staticmethod
    def _owned(conn, claim: Claim):
        row = conn.execute(
            text(
                "SELECT last_event_seq, max_attempts, cancel_requested FROM jobs"
                " WHERE id = :j AND status = 'running' AND fencing_token = :f FOR UPDATE"
            ),
            {"j": claim.job_id, "f": claim.fencing_token},
        ).first()
        if row is None:
            raise LeaseLost("job lease lost; another worker owns it now", job_id=str(claim.job_id))
        return row

    @staticmethod
    def _event(conn, tenant_id, job_id, seq, type_, progress, message) -> None:
        conn.execute(
            text(
                "INSERT INTO job_events (job_id, tenant_id, seq, type, progress, message)"
                " VALUES (:j, :t, :s, :ty, :p, :m)"
            ),
            {"j": job_id, "t": tenant_id, "s": seq, "ty": type_, "p": progress, "m": message},
        )
