"""/api/v2 job endpoints (PLT-03) and snapshot endpoints (PLT-02).

All handlers are sync (FastAPI runs them in its thread pool) except the SSE stream, which is
async and runs each short database read in a worker thread: no transaction is held open while
a stream waits.

Platform modules (job store, registry, snapshot store) need the optional `platform` dependency
group and are imported inside the handlers, so the demo app and the OpenAPI export work
without it (see context.py).
"""

from __future__ import annotations

import asyncio
import threading
import time
from collections import Counter, defaultdict
from typing import TYPE_CHECKING, Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Header, Query, Request, Response
from fastapi.responses import StreamingResponse
from pydantic import ValidationError
from starlette.concurrency import run_in_threadpool

from app.api.errors import ApiError
from app.api.v2 import catalog
from app.api.v2.context import RequestContext, requires
from app.api.v2.schemas import CompileSnapshot, Page, SnapshotSummary
from app.domain.v2.jobs import (
    TERMINAL_JOB_STATUSES,
    JobKind,
    JobRequest,
    JobView,
)
from app.domain.v2.snapshot import WorldSnapshotV2
from app.platform.errors import CapabilityUnavailable, NotFound, TraceDomainError

if TYPE_CHECKING:
    from sqlalchemy import Engine

    from app.jobs.store import JobStore
    from app.platform.snapshot_store import SnapshotRow

SSE_BATCH = 500


class InvalidJobPayload(TraceDomainError):
    status, code = 422, "VALIDATION_ERROR"


class DedicatedEndpoint(TraceDomainError):
    status, code = 422, "USE_DEDICATED_ENDPOINT"


class TooManyStreams(TraceDomainError):
    status, code = 429, "RATE_LIMITED"


class _Streams:
    """In-process SSE stream accounting (bounded memory; one API process = one budget)."""

    def __init__(self) -> None:
        self.lock = threading.Lock()
        self.by_tenant: Counter[UUID] = Counter()

    @property
    def total(self) -> int:
        return sum(self.by_tenant.values())

    def acquire(self, tenant: UUID, total_cap: int, tenant_cap: int) -> None:
        with self.lock:
            if self.total >= total_cap or self.by_tenant[tenant] >= tenant_cap:
                raise TooManyStreams("too many open event streams; retry later")
            self.by_tenant[tenant] += 1

    def release(self, tenant: UUID) -> None:
        with self.lock:
            self.by_tenant[tenant] -= 1
            if self.by_tenant[tenant] <= 0:
                del self.by_tenant[tenant]


STREAMS = _Streams()


def _uuid(value: str, what: str) -> UUID:
    try:
        return UUID(value)
    except ValueError:
        raise NotFound(f"{what} not found") from None


def _summary(row: SnapshotRow) -> SnapshotSummary:
    return SnapshotSummary(
        snapshot_uuid=row.snapshot_uuid,
        snapshot_id=row.snapshot_id,
        revision=row.revision,
        content_hash=row.content_hash,
        active=row.active,
        created_at=row.created_at,
    )


def submit(ctx: RequestContext, request: JobRequest, response: Response) -> JobView:
    """Shared by POST /jobs and POST /snapshots: kind gate, typed payload, tenant checks,
    idempotent enqueue (202 new, 200 replay, 409 conflicting payload, 429 quota)."""
    from app.jobs.handlers import REGISTRY
    from app.jobs.store import JobStore
    from app.platform.snapshot_store import SnapshotStore

    spec = REGISTRY.get(request.kind)
    if spec is None or not spec.allowed_in(ctx.settings.trace_env):
        raise CapabilityUnavailable(
            f"job kind {request.kind.value} is not implemented yet", kind=request.kind.value
        )
    if not spec.direct:
        raise DedicatedEndpoint(
            f"job kind {request.kind.value} is created by its own endpoint, not POST /jobs",
            kind=request.kind.value,
        )
    ctx.require(spec.permission)
    try:
        payload = spec.payload.model_validate(request.payload)
    except ValidationError as exc:
        raise InvalidJobPayload(
            "payload does not match the job kind's schema",
            errors=[
                {"loc": ["payload", *map(str, e["loc"])], "msg": e["msg"]}
                for e in exc.errors(include_url=False)
            ][:20],
        ) from None
    snapshot_hash = getattr(payload, "snapshot_hash", None)
    if snapshot_hash and not SnapshotStore(ctx.engine).owns_hash(ctx.tenant_id, snapshot_hash):
        raise NotFound("snapshot not found", snapshot_hash=snapshot_hash)
    canonical = request.model_copy(update={"payload": payload.model_dump(mode="json")})
    job, created = JobStore(ctx.engine).enqueue(
        ctx.tenant_id, canonical, max_active=ctx.settings.trace_job_max_active_per_tenant
    )
    response.status_code = 202 if created else 200
    return job


def _endpoint(method: str, path: str) -> catalog.Endpoint:
    return next(e for e in catalog.ENDPOINTS if e.method == method and e.path == path)


def _route_args(e: catalog.Endpoint, extra: str = "", replay: bool = False) -> dict:
    from app.api.v2.routes import ERROR_TEXT

    responses: dict = {
        c: {"model": ApiError, "description": ERROR_TEXT.get(c, "Error")} for c in (*e.errors, 503)
    }
    if replay:
        responses[200] = {"model": e.response, "description": "Idempotent replay: existing job"}
    return {
        "response_model": e.response,
        "status_code": e.success,
        "summary": e.summary,
        "description": (
            f"Permission: `{e.permission}`. Idempotency: {e.idempotent or 'n/a'}. "
            f"Pagination: {'cursor' if e.paginated else 'none'}. Ticket: {e.ticket}. {extra}"
        ),
        "tags": [f"v2:{t}" for t in e.tags],
        "responses": responses,
    }


def build_jobs_router() -> APIRouter:
    router = APIRouter()
    org = catalog.ORG

    # ------------------------------------------------------------------ jobs

    create = _endpoint("POST", org + "/jobs")

    @router.post(
        create.path,
        **_route_args(
            create,
            "Returns 202 with a new job, or 200 with the existing job when the same "
            "idempotency_key is replayed with the same request; 409 IDEMPOTENCY_CONFLICT when "
            "the key was used for a different kind, payload or max_attempts. Kinds without a "
            "registered handler answer 501.",
            replay=True,
        ),
    )
    def create_job(
        body: JobRequest,
        response: Response,
        ctx: Annotated[RequestContext, Depends(requires("analysis:run"))],
    ) -> JobView:
        return submit(ctx, body, response)

    get = _endpoint("GET", org + "/jobs/{job_id}")

    @router.get(get.path, **_route_args(get))
    def get_job(
        job_id: str, ctx: Annotated[RequestContext, Depends(requires("analysis:read"))]
    ) -> JobView:
        from app.jobs.store import JobStore

        job = JobStore(ctx.engine).get(ctx.tenant_id, _uuid(job_id, "job"))
        if job is None:
            raise NotFound("job not found")
        return job

    cancel = _endpoint("POST", org + "/jobs/{job_id}/cancel")

    @router.post(
        cancel.path,
        **_route_args(
            cancel,
            "Queued: cancelled at once. Running: cancel_requested is set and the worker stops "
            "at its next checkpoint. Already cancelled: unchanged. Succeeded/failed: 409 "
            "JOB_FINISHED.",
        ),
    )
    def cancel_job(
        job_id: str, ctx: Annotated[RequestContext, Depends(requires("analysis:run"))]
    ) -> JobView:
        from app.jobs.store import JobStore

        job = JobStore(ctx.engine).request_cancel(ctx.tenant_id, _uuid(job_id, "job"))
        if job is None:
            raise NotFound("job not found")
        return job

    events = _endpoint("GET", org + "/jobs/{job_id}/events")

    @router.get(
        events.path,
        **_route_args(
            events,
            "JSON (default): events with seq > after_seq, at most `limit`. With "
            "`Accept: text/event-stream`: Server-Sent Events, `id` = seq, `event: job`; resume "
            "with the Last-Event-ID header; `: keep-alive` comments while idle; the stream "
            "closes after the terminal event or after the server's maximum stream duration "
            "(reconnect with Last-Event-ID). Authentication uses the session cookie, never a "
            "query parameter.",
        ),
    )
    async def job_events(
        request: Request,
        job_id: str,
        ctx: Annotated[RequestContext, Depends(requires("analysis:read"))],
        after_seq: Annotated[int, Query(ge=0)] = 0,
        limit: Annotated[int, Query(ge=1, le=SSE_BATCH)] = SSE_BATCH,
        last_event_id: Annotated[str | None, Header()] = None,
    ):
        from app.jobs.store import JobStore

        job = _uuid(job_id, "job")
        store = JobStore(ctx.engine)
        if "text/event-stream" not in request.headers.get("accept", ""):
            batch = await run_in_threadpool(store.event_batch, ctx.tenant_id, job, after_seq, limit)
            if batch is None:
                raise NotFound("job not found")
            return batch[1]
        start = after_seq
        if last_event_id is not None:
            try:
                start = max(0, int(last_event_id))
            except ValueError:
                raise InvalidJobPayload("Last-Event-ID must be an event sequence number") from None
        first = await run_in_threadpool(store.event_batch, ctx.tenant_id, job, start, SSE_BATCH)
        if first is None:  # decide 404 before the stream starts
            raise NotFound("job not found")
        s = ctx.settings
        STREAMS.acquire(ctx.tenant_id, s.trace_sse_max_streams, s.trace_sse_max_streams_per_tenant)
        return StreamingResponse(
            _sse(request, store, ctx, job, start, first),
            media_type="text/event-stream",
            headers={"Cache-Control": "no-store", "X-Accel-Buffering": "no"},
        )

    def _still_allowed(request: Request, ctx: RequestContext) -> bool:
        """The stream's caller still has a live session and still reads analyses here
        (security-tenancy.md: a revoked membership or logout ends an open stream)."""
        from app.api.v2.context import SESSION_COOKIE, identity_for, load_membership

        try:
            principal = identity_for(ctx.settings).authenticate(request.cookies.get(SESSION_COOKIE))
        except TraceDomainError:  # logged out, expired, or the login provider is unreachable
            return False  # fail closed; the browser reconnects and gets the real answer
        if principal.user_id != ctx.tenant.user_id:
            return False
        membership = load_membership(ctx.engine, ctx.tenant_id, principal.user_id)
        return membership is not None and "analysis:read" in membership.permissions

    async def _sse(
        request: Request, store: JobStore, ctx: RequestContext, job: UUID, seq: int, batch
    ):
        settings, tenant = ctx.settings, ctx.tenant_id
        started = idle_since = checked = time.monotonic()
        try:
            yield "retry: 2000\n\n"
            while True:
                status, items = batch
                for event in items:
                    seq = event.seq
                    yield f"id: {seq}\nevent: job\ndata: {event.model_dump_json()}\n\n"
                if items:
                    idle_since = time.monotonic()
                # status was read before the events in the same transaction, and a terminal
                # status commits together with its terminal event: nothing can follow it.
                if status in TERMINAL_JOB_STATUSES and len(items) < SSE_BATCH:
                    return
                now = time.monotonic()
                if now - started >= settings.trace_sse_max_duration_s:
                    return
                if len(items) < SSE_BATCH:
                    if now - idle_since >= settings.trace_sse_heartbeat_s:
                        yield ": keep-alive\n\n"
                        idle_since = now
                    await asyncio.sleep(settings.trace_sse_poll_s)
                if await request.is_disconnected():
                    return
                if time.monotonic() - checked >= settings.trace_sse_recheck_s:
                    if not await run_in_threadpool(_still_allowed, request, ctx):
                        return  # access revoked: end the stream; a reconnect gets 401/404
                    checked = time.monotonic()
                batch = await run_in_threadpool(store.event_batch, tenant, job, seq, SSE_BATCH)
                if batch is None:
                    return
        finally:
            STREAMS.release(tenant)

    # ------------------------------------------------------------------ snapshots

    compile_ = _endpoint("POST", org + "/snapshots")

    @router.post(
        compile_.path,
        **_route_args(
            compile_,
            "Enqueues a snapshot.compile job that rebuilds the snapshot from the current "
            "network records with the settings of the organization's latest snapshot (revision "
            "+1 if the content changed, deduplicated otherwise). 409 NO_BASELINE_SNAPSHOT if "
            "the organization has no snapshot yet: create the first one with POST /jobs "
            "(kind snapshot.compile, explicit settings) or an import. The job result holds the "
            "validation report.",
            replay=True,
        ),
    )
    def compile_snapshot(
        body: CompileSnapshot,
        response: Response,
        ctx: Annotated[RequestContext, Depends(requires("snapshot:activate"))],
    ) -> JobView:
        from app.platform.snapshot_store import NoBaseline, SnapshotStore

        if not SnapshotStore(ctx.engine).has_baseline(ctx.tenant_id):
            raise NoBaseline(
                "no snapshot yet: create the first one with POST /jobs (kind snapshot.compile,"
                " explicit settings) or an import"
            )
        request = JobRequest(
            kind=JobKind.SNAPSHOT_COMPILE, idempotency_key=body.idempotency_key, payload={}
        )
        return submit(ctx, request, response)

    listing = _endpoint("GET", org + "/snapshots")

    @router.get(listing.path, **_route_args(listing, "Newest first."))
    def list_snapshots(
        ctx: Annotated[RequestContext, Depends(requires("snapshot:read"))],
        cursor: Annotated[str | None, Query(max_length=200)] = None,
        limit: Annotated[int, Query(ge=1, le=200)] = 50,
    ) -> Page[SnapshotSummary]:
        from app.platform.snapshot_store import SnapshotStore

        rows, next_cursor = SnapshotStore(ctx.engine).list(
            ctx.tenant_id, cursor=cursor, limit=limit
        )
        return Page[SnapshotSummary](items=[_summary(r) for r in rows], next_cursor=next_cursor)

    one = _endpoint("GET", org + "/snapshots/{snapshot_uuid}")

    @router.get(one.path, **_route_args(one))
    def get_snapshot(
        snapshot_uuid: str, ctx: Annotated[RequestContext, Depends(requires("snapshot:read"))]
    ) -> WorldSnapshotV2:
        from app.platform.snapshot_store import SnapshotStore

        snapshot = SnapshotStore(ctx.engine).get(ctx.tenant_id, _uuid(snapshot_uuid, "snapshot"))
        if snapshot is None:
            raise NotFound("snapshot not found")
        return snapshot

    return router


def job_metrics(engine: Engine | None) -> str:
    """Prometheus text for job queues, outbox states (PLT-04) and open SSE streams (PLT-06).

    Queue state is read from PostgreSQL at scrape time (JobStore.queue_metrics), so it is
    correct whatever the number of API and worker processes; several API replicas report the
    same values (aggregate with max(), not sum()). Labels: queue, status and kind are closed
    sets (unknown kinds become `other`). No tenant, job or user identifiers."""
    from app.jobs.metrics import KINDS
    from app.platform.metrics import OTHER, render_gauges

    text_ = render_gauges(
        "trace_sse_streams", "Open job event streams in this API process.", [({}, STREAMS.total)]
    )
    if engine is None:
        return text_
    from app.jobs.store import JobStore
    from app.platform.db import pool_status

    snapshot = JobStore(engine).queue_metrics()
    by_status: dict[tuple[str, str], int] = defaultdict(int)
    by_kind: dict[tuple[str, str, str], int] = defaultdict(int)
    oldest: dict[str, float] = {}
    ready: dict[str, float] = {}
    expired: dict[str, int] = defaultdict(int)
    for row in snapshot.rows:
        by_status[(row.queue, row.status)] += row.jobs
        if row.kind is not None:
            kind = row.kind if row.kind in KINDS else OTHER
            by_kind[(row.queue, kind, row.status)] += row.jobs
        if row.status == "queued":
            if row.oldest_queued_s is not None:
                oldest[row.queue] = max(oldest.get(row.queue, 0.0), row.oldest_queued_s)
            if snapshot.detailed:
                ready.setdefault(row.queue, 0.0)
                if row.oldest_ready_s is not None:
                    ready[row.queue] = max(ready[row.queue], row.oldest_ready_s)
        if snapshot.detailed:
            expired[row.queue] += row.expired_leases
    text_ += render_gauges(
        "trace_jobs",
        "Jobs by queue and status (all tenants, from PostgreSQL).",
        [({"queue": q, "status": st}, n) for (q, st), n in sorted(by_status.items())],
    )
    text_ += render_gauges(
        "trace_job_oldest_queued_seconds",
        "Age since creation of the oldest queued job per queue (includes retry backoff).",
        [({"queue": q}, round(age, 3)) for q, age in sorted(oldest.items())],
    )
    text_ += render_gauges(
        "trace_job_detail_metrics_available",
        "1 if the database offers per-kind and lease metrics (trace_job_metrics()).",
        [({}, int(snapshot.detailed))],
    )
    if snapshot.detailed:
        text_ += render_gauges(
            "trace_jobs_by_kind",
            "Jobs by queue, kind and status (all tenants, from PostgreSQL).",
            [
                ({"queue": q, "kind": k, "status": st}, n)
                for (q, k, st), n in sorted(by_kind.items())
            ],
        )
        text_ += render_gauges(
            "trace_job_oldest_ready_seconds",
            "Time the oldest claimable queued job has waited since it became claimable.",
            [({"queue": q}, round(age, 3)) for q, age in sorted(ready.items())],
        )
        text_ += render_gauges(
            "trace_job_expired_leases",
            "Running jobs whose lease expired and that no reaper has recovered yet.",
            [({"queue": q}, n) for q, n in sorted(expired.items())],
        )
    text_ += render_gauges(
        "trace_db_pool_connections",
        "Connections of this process's database pool.",
        [({"state": k}, v) for k, v in sorted(pool_status(engine).items())],
    )
    from app.jobs.outbox import outbox_stats

    outbox = outbox_stats(engine)
    text_ += render_gauges(
        "trace_outbox_events",
        "Outbox events by state (pending, published, failed).",
        [({"state": st}, n) for st, n, _ in outbox],
    )
    text_ += render_gauges(
        "trace_outbox_oldest_seconds",
        "Age of the oldest event per outbox state.",
        [({"state": st}, round(age, 3)) for st, _, age in outbox if age is not None],
    )
    return text_ + render_gauges(
        "trace_job_metrics_up", "1 if job metrics were read from PostgreSQL.", [({}, 1)]
    )
