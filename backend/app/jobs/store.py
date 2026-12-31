"""Durable job store on PostgreSQL (ADR 0005, docs/architecture/jobs-and-events.md).

Tenant-facing calls run in `tenant_tx`, so forced row-level security scopes every statement to
the caller's organization; another tenant's job is simply not found. Worker-facing calls are
fenced: every write checks `status = 'running' AND fencing_token = <claim token>` under a row
lock, so a worker whose lease expired (and whose job was re-claimed) can never write a
progress event, a result or a status again (`LeaseLost`). Each state change and its job event
(and, for terminal states, its `job.completed` outbox row) commit in one transaction, and
event `seq` is allocated under the same row lock, so events appear in strictly increasing
`seq` order, with no gap.

State machine (canonical names, app.domain.v2.jobs.JobStatus):

    queued    -> running            claim (SKIP LOCKED, lease + fencing token, attempt + 1)
    queued    -> cancelled          cancel request
    running   -> succeeded          result written with a valid token
    running   -> failed             permanent error, or retryable error with no attempt left
    running   -> queued             retryable error with attempts left (backoff + jitter),
                                    or lease expired (reaper)
    running   -> cancelled          worker stops at a checkpoint after a cancel request, or
                                    the lease expires while a cancel was requested
    terminal  -> (nothing)          succeeded / failed / cancelled are final
"""

from __future__ import annotations

import json
import logging
import random
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any
from uuid import UUID

from sqlalchemy import Connection, Engine, text

from app.domain.v2.jobs import (
    QUEUE_OF,
    TERMINAL_JOB_STATUSES,
    JobEvent,
    JobQueue,
    JobRequest,
    JobStatus,
    JobView,
)
from app.platform.db import system_tx, tenant_tx
from app.platform.errors import Conflict, LeaseLost, TraceDomainError
from app.platform.ids import current_correlation_id, new_id

_VIEW_COLUMNS = (
    "id, tenant_id, kind, queue, status, attempt, max_attempts, progress, cancel_requested,"
    " created_at, started_at, finished_at, error_code, error_message, result, last_event_seq"
)
MAX_BACKOFF_S = 300.0
log = logging.getLogger("trace.jobs")


class IdempotencyConflict(Conflict):
    code = "IDEMPOTENCY_CONFLICT"


class JobFinished(Conflict):
    code = "JOB_FINISHED"


class QuotaExceeded(TraceDomainError):
    status, code = 429, "RATE_LIMITED"


@dataclass(frozen=True)
class Claim:
    job_id: UUID
    tenant_id: UUID
    kind: str
    payload: dict[str, Any]
    attempt: int
    max_attempts: int
    fencing_token: int


@dataclass(frozen=True)
class LeaseState:
    cancel_requested: bool


@dataclass(frozen=True)
class QueueRow:
    queue: str
    kind: str | None
    """None when the database only offers per-(queue, status) aggregates."""
    status: str
    jobs: int
    oldest_queued_s: float | None
    """Age since creation of the oldest queued job (includes retry backoff)."""
    oldest_ready_s: float | None = None
    """Age since it became claimable (max(created_at, run_after)) of the oldest claimable job."""
    expired_leases: int = 0
    """Running jobs whose lease has expired and that no reaper has recovered yet."""


@dataclass(frozen=True)
class QueueMetrics:
    detailed: bool
    rows: list[QueueRow]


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


def _event_view(r) -> JobEvent:
    return JobEvent(
        job_id=r.job_id, seq=r.seq, type=r.type, at=r.at, progress=r.progress, message=r.message
    )


def backoff_seconds(attempt: int, rng: random.Random | None = None) -> float:
    """Exponential backoff 2^attempt s, plus up to 25 % jitter, capped at 5 minutes."""
    base = min(2.0**attempt, MAX_BACKOFF_S)
    return min(base * (1 + 0.25 * (rng or random).random()), MAX_BACKOFF_S)


class JobStore:
    def __init__(self, engine: Engine) -> None:
        self.engine = engine

    # ------------------------------------------------------------- tenant-facing API

    def enqueue(
        self, tenant_id: UUID, request: JobRequest, *, max_active: int | None = None
    ) -> tuple[JobView, bool]:
        """Returns (job, created).

        * The same idempotency key with the same kind, payload and max_attempts returns the
          existing job (created = False), whatever its state.
        * The same key with a different request raises IdempotencyConflict (HTTP 409).
        * Keys are scoped to the tenant: the same key in another tenant is unrelated.
        * `max_active` caps the tenant's queued + running jobs (QuotaExceeded, HTTP 429).

        Concurrent submits with one key are safe: the unique constraint lets one INSERT win;
        the others wait for its commit and then read the winner's row.
        """
        with tenant_tx(self.engine, tenant_id) as conn:
            return self.enqueue_in(conn, tenant_id, request, max_active=max_active)

    def enqueue_in(
        self, conn, tenant_id: UUID, request: JobRequest, *, max_active: int | None = None
    ) -> tuple[JobView, bool]:
        """`enqueue` inside the caller's `tenant_tx`, so a domain row (an analysis) and its
        job commit or roll back together."""
        payload = json.dumps(request.payload)
        existing = self._by_key(conn, request)
        if existing is not None:
            return existing, False
        if max_active is not None:
            # Serialise the count + insert of one tenant; other tenants are unaffected.
            conn.execute(
                text("SELECT pg_advisory_xact_lock(hashtextextended(:t, 7))"),
                {"t": str(tenant_id)},
            )
            active = conn.execute(
                text("SELECT count(*) FROM jobs WHERE status IN ('queued', 'running')")
            ).scalar_one()
            if active >= max_active:
                raise QuotaExceeded("too many active jobs for this organization", limit=max_active)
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
                "p": payload,
                "key": request.idempotency_key,
                "m": request.max_attempts,
            },
        ).first()
        if row is None:  # lost the race to a concurrent submit with the same key
            winner = self._by_key(conn, request)
            assert winner is not None
            return winner, False
        conn.execute(
            text(
                "INSERT INTO job_events (job_id, tenant_id, seq, type) VALUES (:j, :t, 1, 'QUEUED')"
            ),
            {"j": row.id, "t": tenant_id},
        )
        # Joins the API request (correlation id) to the worker's job.claimed/job.finished log
        # lines (job id). No tenant id, payload or idempotency key. Logged inside the
        # transaction: an enqueue that later rolls back (with its analysis) still logs.
        log.info(
            json.dumps(
                {
                    "event": "job.enqueued",
                    "job_id": str(row.id),
                    "kind": row.kind,
                    "queue": row.queue,
                    "correlation_id": current_correlation_id(),
                },
                sort_keys=True,
            )
        )
        return _view(row), True

    @staticmethod
    def _by_key(conn, request: JobRequest) -> JobView | None:
        row = conn.execute(
            text(
                f"SELECT {_VIEW_COLUMNS}, payload = CAST(:p AS jsonb) AS same_payload"
                " FROM jobs WHERE idempotency_key = :key"
            ),
            {"key": request.idempotency_key, "p": json.dumps(request.payload)},
        ).first()
        if row is None:
            return None
        if (
            row.kind != request.kind.value
            or not row.same_payload
            or row.max_attempts != request.max_attempts
        ):
            raise IdempotencyConflict(
                "idempotency key already used for a different request",
                job_id=str(row.id),
            )
        return _view(row)

    def get(self, tenant_id: UUID, job_id: UUID) -> JobView | None:
        with tenant_tx(self.engine, tenant_id) as conn:
            row = conn.execute(
                text(f"SELECT {_VIEW_COLUMNS} FROM jobs WHERE id = :j"), {"j": job_id}
            ).first()
        return _view(row) if row else None

    def events(self, tenant_id: UUID, job_id: UUID, after_seq: int = 0) -> list[JobEvent] | None:
        batch = self.event_batch(tenant_id, job_id, after_seq, limit=None)
        return None if batch is None else batch[1]

    def event_batch(
        self, tenant_id: UUID, job_id: UUID, after_seq: int, limit: int | None = 500
    ) -> tuple[JobStatus, list[JobEvent]] | None:
        """(current status, events with seq > after_seq) in one short transaction, or None if
        the job is not visible to this tenant. Used by the JSON endpoint and each SSE poll."""
        with tenant_tx(self.engine, tenant_id) as conn:
            status = conn.execute(
                text("SELECT status FROM jobs WHERE id = :j"), {"j": job_id}
            ).scalar_one_or_none()
            if status is None:
                return None
            rows = conn.execute(
                text(
                    "SELECT job_id, seq, type, at, progress, message FROM job_events"
                    " WHERE job_id = :j AND seq > :s ORDER BY seq" + (" LIMIT :n" if limit else "")
                ),
                {"j": job_id, "s": after_seq, "n": limit},
            ).all()
        return JobStatus(status), [_event_view(r) for r in rows]

    def request_cancel(self, tenant_id: UUID, job_id: UUID) -> JobView | None:
        """Cooperative cancellation; None if the job is not visible to this tenant.

        * queued: cancelled at once (it never starts: claiming needs status = 'queued').
        * running: `cancel_requested` is set; the job keeps status running until the worker
          reaches a checkpoint (or its lease expires) and then ends as cancelled. Repeated
          requests change nothing and add no event.
        * cancelled: returned unchanged (repeatable).
        * succeeded / failed: JobFinished (HTTP 409); a result is never altered afterwards.
        """
        with tenant_tx(self.engine, tenant_id) as conn:
            row = conn.execute(
                text(
                    "SELECT status, last_event_seq, cancel_requested, kind FROM jobs"
                    " WHERE id = :j FOR UPDATE"
                ),
                {"j": job_id},
            ).first()
            if row is None:
                return None
            if row.status in (JobStatus.SUCCEEDED, JobStatus.FAILED):
                raise JobFinished(f"job already {row.status}", status=row.status)
            seq = row.last_event_seq + 1
            if row.status == JobStatus.QUEUED:
                self._event(conn, tenant_id, job_id, seq, "CANCELLED", None, "cancelled")
                conn.execute(
                    text(
                        "UPDATE jobs SET status = 'cancelled', cancel_requested = true,"
                        " finished_at = now(), last_event_seq = :s WHERE id = :j"
                    ),
                    {"s": seq, "j": job_id},
                )
                self._completed(conn, tenant_id, job_id, row.kind, "cancelled")
            elif row.status == JobStatus.RUNNING and not row.cancel_requested:
                self._event(conn, tenant_id, job_id, seq, "CANCEL_REQUESTED", None, "")
                conn.execute(
                    text(
                        "UPDATE jobs SET cancel_requested = true, last_event_seq = :s WHERE id = :j"
                    ),
                    {"s": seq, "j": job_id},
                )
            view = conn.execute(
                text(f"SELECT {_VIEW_COLUMNS} FROM jobs WHERE id = :j"), {"j": job_id}
            ).one()
        return _view(view)

    # ------------------------------------------------------------- worker-facing API

    def claim(
        self, queue: JobQueue, worker: str, lease_seconds: int = 30, tenant_cap: int = 4
    ) -> Claim | None:
        with system_tx(self.engine) as conn:
            row = conn.execute(
                text("SELECT * FROM trace_claim_job(:q, :w, :l, :c)"),
                {"q": queue.value, "w": worker, "l": lease_seconds, "c": tenant_cap},
            ).first()
        if row is None:
            return None
        return Claim(
            row.job_id,
            row.tenant_id,
            row.kind,
            row.payload,
            row.attempt,
            row.max_attempts,
            row.fencing_token,
        )

    def requeue_expired(self) -> int:
        with system_tx(self.engine) as conn:
            return conn.execute(text("SELECT trace_requeue_expired()")).scalar_one()

    def stats(self) -> list[tuple[str, str, int, float | None]]:
        """(queue, status, count, oldest queued age in s) without tenant identifiers."""
        with system_tx(self.engine) as conn:
            rows = conn.execute(text("SELECT * FROM trace_job_stats()")).all()
        return [(r.queue, r.status, r.jobs, r.oldest_queued_s) for r in rows]

    def queue_wait_seconds(self, claim: Claim) -> float | None:
        """How long the claimed job was claimable before this claim (metrics only):
        now - max(created_at, run_after), so a retry's backoff does not count as waiting."""
        with tenant_tx(self.engine, claim.tenant_id) as conn:
            return conn.execute(
                text(
                    "SELECT extract(epoch FROM now() - GREATEST(created_at, run_after))::float8"
                    " FROM jobs WHERE id = :j"
                ),
                {"j": claim.job_id},
            ).scalar_one_or_none()

    def queue_metrics(self) -> QueueMetrics:
        """Cross-tenant job aggregates for /metrics, read at scrape time (PLT-06).

        The app role cannot aggregate across tenants (forced RLS), so this goes through
        SECURITY DEFINER functions that return counts only, never tenant or job ids:

        * `trace_job_metrics()` (proposed migration, see docs/observability/METRICS.md):
          per (queue, kind, status) counts, oldest claimable age and expired leases;
        * otherwise `trace_job_stats()` (migration 0002): per (queue, status) counts and
          the oldest queued age only (`detailed` is False).
        """
        with system_tx(self.engine) as conn:
            detailed = conn.execute(
                text(
                    "SELECT CASE WHEN to_regprocedure('trace_job_metrics()') IS NULL THEN false"
                    " ELSE has_function_privilege(to_regprocedure('trace_job_metrics()'),"
                    " 'EXECUTE') END"
                )
            ).scalar_one()
            if detailed:
                rows = conn.execute(text("SELECT * FROM trace_job_metrics()")).all()
                return QueueMetrics(
                    True,
                    [
                        QueueRow(
                            r.queue,
                            r.kind,
                            r.status,
                            r.jobs,
                            r.oldest_queued_s,
                            r.oldest_ready_s,
                            r.expired_leases,
                        )
                        for r in rows
                    ],
                )
            rows = conn.execute(text("SELECT * FROM trace_job_stats()")).all()
        return QueueMetrics(
            False,
            [QueueRow(r.queue, None, r.status, r.jobs, r.oldest_queued_s) for r in rows],
        )

    def heartbeat(self, claim: Claim, lease_seconds: int = 30) -> LeaseState:
        """Extends the lease (fenced). Raises LeaseLost if another attempt owns the job."""
        with tenant_tx(self.engine, claim.tenant_id) as conn:
            row = self._owned(conn, claim)
            conn.execute(
                text(
                    "UPDATE jobs SET lease_expires_at = now() + make_interval(secs => :l)"
                    " WHERE id = :j"
                ),
                {"l": lease_seconds, "j": claim.job_id},
            )
            return LeaseState(cancel_requested=row.cancel_requested)

    def progress(self, claim: Claim, fraction: float, message: str = "") -> bool:
        """Records progress (fenced); returns False when cancellation was requested."""
        fraction = min(max(fraction, 0.0), 1.0)
        with tenant_tx(self.engine, claim.tenant_id) as conn:
            row = self._owned(conn, claim)
            seq = row.last_event_seq + 1
            self._event(
                conn, claim.tenant_id, claim.job_id, seq, "PROGRESS", fraction, message[:300]
            )
            conn.execute(
                text("UPDATE jobs SET progress = :p, last_event_seq = :s WHERE id = :j"),
                {"p": fraction, "s": seq, "j": claim.job_id},
            )
            return not row.cancel_requested

    def succeed(
        self,
        claim: Claim,
        result: dict[str, Any],
        write: Callable[[Connection], None] | None = None,
    ) -> None:
        """Result, status, terminal event and outbox row commit together (fenced). A cancel
        request that arrives after the work is done does not discard the result: the job
        ends `succeeded` with `cancel_requested = true`.

        `write` (optional) persists the handler's domain rows (e.g. analysis scenarios) in the
        same transaction, after the fence check: a worker that lost its lease writes nothing,
        and a failed write leaves the job running (retried like any handler error)."""
        with tenant_tx(self.engine, claim.tenant_id) as conn:
            row = self._owned(conn, claim)
            if write is not None:
                write(conn)
            seq = row.last_event_seq + 1
            self._event(conn, claim.tenant_id, claim.job_id, seq, "SUCCEEDED", 1.0, "")
            conn.execute(
                text(
                    "UPDATE jobs SET status = 'succeeded', progress = 1,"
                    " result = CAST(:r AS jsonb), finished_at = now(), lease_owner = NULL,"
                    " lease_expires_at = NULL, error_code = NULL, error_message = NULL,"
                    " last_event_seq = :s WHERE id = :j"
                ),
                {"r": json.dumps(result), "s": seq, "j": claim.job_id},
            )
            self._completed(conn, claim.tenant_id, claim.job_id, claim.kind, "succeeded")

    def cancelled(self, claim: Claim) -> None:
        self._finish(claim, "cancelled", "CANCELLED", None, None)

    def fail(
        self,
        claim: Claim,
        code: str,
        message: str,
        *,
        retryable: bool,
        backoff_s: float | None = None,
    ) -> JobStatus:
        """Retry (back to queued, with backoff) only if the error is retryable, attempts
        remain and no cancellation was requested; otherwise the job ends failed (or
        cancelled, if a cancel was requested). Returns the resulting status."""
        with tenant_tx(self.engine, claim.tenant_id) as conn:
            row = self._owned(conn, claim)
            seq = row.last_event_seq + 1
            if row.cancel_requested:
                pass  # fall through to the terminal transition below
            elif retryable and claim.attempt < row.max_attempts:
                delay = backoff_s if backoff_s is not None else backoff_seconds(claim.attempt)
                self._event(conn, claim.tenant_id, claim.job_id, seq, "RETRY_SCHEDULED", None, code)
                conn.execute(
                    text(
                        "UPDATE jobs SET status = 'queued', lease_owner = NULL,"
                        " lease_expires_at = NULL, error_code = :c, error_message = :m,"
                        " run_after = now() + make_interval(secs => :b), last_event_seq = :s"
                        " WHERE id = :j"
                    ),
                    {"c": code, "m": message[:300], "b": delay, "s": seq, "j": claim.job_id},
                )
                return JobStatus.QUEUED
            cancel = row.cancel_requested
        if cancel:
            self._finish(claim, "cancelled", "CANCELLED", None, None)
            return JobStatus.CANCELLED
        self._finish(claim, "failed", "FAILED", code, message)
        return JobStatus.FAILED

    # ------------------------------------------------------------- internals

    def _finish(self, claim: Claim, status: str, event: str, code: str | None, msg: str | None):
        with tenant_tx(self.engine, claim.tenant_id) as conn:
            row = self._owned(conn, claim)
            seq = row.last_event_seq + 1
            self._event(
                conn, claim.tenant_id, claim.job_id, seq, event, None, (code or msg or "")[:300]
            )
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
            self._completed(conn, claim.tenant_id, claim.job_id, claim.kind, status)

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
    def _completed(conn, tenant_id, job_id, kind: str, status: str) -> None:
        """Transactional outbox (published by the PLT-04 relay, not by this process)."""
        assert JobStatus(status) in TERMINAL_JOB_STATUSES
        conn.execute(
            text(
                "INSERT INTO outbox (tenant_id, topic, payload)"
                " VALUES (:t, 'job.completed', CAST(:p AS jsonb))"
            ),
            {
                "t": tenant_id,
                "p": json.dumps({"job_id": str(job_id), "kind": kind, "status": status}),
            },
        )

    @staticmethod
    def _event(conn, tenant_id, job_id, seq, type_, progress, message) -> None:
        conn.execute(
            text(
                "INSERT INTO job_events (job_id, tenant_id, seq, type, progress, message)"
                " VALUES (:j, :t, :s, :ty, :p, :m)"
            ),
            {"j": job_id, "t": tenant_id, "s": seq, "ty": type_, "p": progress, "m": message},
        )
