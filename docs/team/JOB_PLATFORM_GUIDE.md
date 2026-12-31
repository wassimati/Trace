# Job platform integration guide (PLT-03, PLT-02)

For: Soultane (AI and analysis handlers), Aya 1 (identity, network CRUD, activation,
imports), Aya 2 (UI streams, dashboards, golden checks). Architecture and guarantees:
[job-platform.md](../architecture/job-platform.md). Questions and reviews: Wassim.

Status: on `feat/v2-wassim-platform-jobs`, **in review**. Build on it after it merges into
`develop`; until then, branch from it and expect small review changes.

## Run it locally

```bash
make platform-test     # throwaway PostgreSQL on 127.0.0.1:55432, all tests/platform
# or a persistent stack (pick a free port if 5432 is taken on your machine):
TRACE_PG_PORT=55433 make platform-up      # PostgreSQL + migrations + cpu/io workers
```

API against that stack (`.env`, never committed):

```
TRACE_FEATURE_API_V2=true
TRACE_DATABASE_URL=postgresql+psycopg://trace_app:<TRACE_APP_PASSWORD>@localhost:55433/trace
TRACE_DEV_AUTH=true        # TEST/DEV ONLY: cookie trace_session=dev.<user uuid>
```

Organizations, users and memberships are provisioned out of band until TEN-03; the
`member` fixture in `backend/tests/platform/test_jobs_api.py` shows the two inserts.

## Everyone: the HTTP contract

| Call | Answers |
|---|---|
| `POST /api/v2/orgs/{org}/jobs` `{kind, payload, idempotency_key, max_attempts?}` | 202 new · 200 replay · 409 `IDEMPOTENCY_CONFLICT` · 422 · 429 · 501 kind not implemented |
| `GET …/jobs/{id}` | JobView (`status`, `progress`, `attempt`, `result`, `error_code`) |
| `POST …/jobs/{id}/cancel` | 202 (repeatable) · 409 `JOB_FINISHED` |
| `GET …/jobs/{id}/events?after_seq=N&limit=M` | `JobEvent[]` |
| same, `Accept: text/event-stream`, `Last-Event-ID: N` | SSE, `id` = seq, `event: job`, `: keep-alive`, closes after the terminal event |
| `POST …/snapshots` `{idempotency_key}` | JobView of a `snapshot.compile` job · 409 `NO_BASELINE_SNAPSHOT` |
| `GET …/snapshots?cursor=&limit=` · `GET …/snapshots/{uuid}` | `Page[SnapshotSummary]` · `WorldSnapshotV2` |

Another organization's job or snapshot is always **404**, never 403. Generate a fresh
`idempotency_key` per user intent (for example a UUID when the user clicks "Run"), and reuse
it when retrying the same request after a network error.

## Everyone: reacting to events (outbox consumers, PLT-04)

State changes write an outbox row in their own transaction (`job.completed`,
`snapshot.created`, `decision.approved`). The io worker's relay delivers each row **at least
once** to the consumers registered for its topic, in **no guaranteed order**. To react to one
(for example a notification on `decision.approved`, TEN-*):

```python
from app.jobs.outbox import Consumer, ConsumerError, OutboxEvent, register_consumer

def on_decision(conn, event: OutboxEvent) -> None:
    # runs inside tenant_tx(event.tenant_id), once per event id for this consumer name;
    # write only through `conn`. For an e-mail/HTTP call, enqueue an io job here
    # (JobStore.enqueue_in(conn, ..., idempotency_key=f"notify-{event.event_id}")).
    ...

register_consumer(Consumer("notifications.decision", {"decision.approved"}, on_decision))
```

Raise `ConsumerError("SOME_CODE")` for a retryable failure, `retryable=False` to send the
event straight to the dead letter; any other exception counts as `CONSUMER_ERROR` (retried).
Never put secrets or exception text in codes. Never rename a consumer that has run in
production (the name is its dedupe key). Add a fixed import of your module to
`_register_module_consumers()` at the end of `app/jobs/outbox.py` so the io worker loads it
(that file is Wassim's: say so in your PR). Semantics and operator
note: [jobs-and-events.md](../architecture/jobs-and-events.md#relay-as-implemented-plt-04).

## Soultane: writing a job handler (analysis.*, ai.intake)

`analysis.recover` now exists (ENG-05, `backend/app/jobs/analysis_recover.py`, see
[ENG05_ANALYSES_GUIDE.md](ENG05_ANALYSES_GUIDE.md)); the sketch below is the pattern for other
kinds. Handlers that also persist domain rows return `Finalize(result, write)` so the rows
commit in the fenced success transaction.

```python
# backend/app/recovery/jobs.py (your module) — imported from app/jobs/handlers.py
from app.domain.v2.analysis import SnapshotHash
from app.domain.v2.common import V2Model
from app.domain.v2.jobs import JobKind
from app.jobs.handlers import JobContext, JobSpec, PermanentError, RetryableError, register

class RecoverPayload(V2Model):
    snapshot_hash: SnapshotHash      # checked at creation: must belong to the caller's tenant
    incident_id: str
    budget: int = 100

def recover(ctx: JobContext, p: RecoverPayload) -> dict:
    snapshot = ctx.load_snapshot(p.snapshot_hash)   # immutable, tenant-scoped, hash re-checked
    for i, candidate in enumerate(search(snapshot, p)):
        ctx.progress(i / p.budget, "evaluating")   # PROGRESS event + cancel/timeout checkpoint
        ...
    return {"schema": "analysis.recover/1", "best": ..., "origin": "ENGINE"}

register(JobSpec(JobKind.ANALYSIS_RECOVER, RecoverPayload, recover,
                 permission="analysis:run", timeout_s=600))
```

Rules:

- The handler gets `ctx` (`job_id`, `tenant_id`, `attempt`, `max_attempts`,
  `correlation_id`, `checkpoint()`, `progress()`, `load_snapshot()`, `engine`) and the
  validated payload. Return JSON only; money as integer minor units; tag `origin` honestly.
- Call `ctx.progress()` at meaningful steps (each call is one small transaction), and
  `ctx.checkpoint()` inside long loops: both raise when the job is cancelled, timed out or
  its lease was lost. Never catch `Cancelled` or `LeaseLost`.
- Raise `RetryableError` for transient faults (provider 503/timeouts), `PermanentError(code,
  message)` for faults a retry cannot fix. Anything else is permanent (`HANDLER_ERROR`).
- A crashed attempt may have run partly; keep side effects idempotent. Pure engine work is.
- `ai.intake` runs on the `io` queue. LLM calls still go through the existing bounded
  budget; durable reservations are AI-13 (needs this PR).
- Test with `run_one(JobStore(engine), JobQueue.CPU, "w")` as in
  `backend/tests/platform/test_jobs_runtime_and_snapshots.py`; CI runs `tests/platform` on
  PostgreSQL and fails on any skip.

## Aya 1: identity, network CRUD, activation, imports

- **TEN-02 (identity):** replace `identity_for()` in `backend/app/api/v2/context.py` with
  your OIDC/BFF adapter (cookie `trace_session`). Keep `DevCookieIdentity` for tests or
  delete it; the rest of `requires(permission)` (membership in `tenant_tx`, 404 for
  non-members, 403 for missing permission) stays. This file is mine; I will review your
  change rather than block it.
- **TEN-04 (network CRUD):** your handlers call `NetworkStore`
  (`backend/app/platform/network_store.py`): `list(tenant, entity, after=, limit=)`,
  `get`, `create`, `replace(..., expected_version=)` (map `VersionMismatch` to 412 for
  If-Match), `delete(..., expected_version=)`. Records are validated against the
  WorldSnapshotV2 item model on every write (`InvalidRecord` → 422). Cross-record checks
  happen at compile time, by design.
- **TEN-06 (activation):** `SnapshotStore.activate(tenant, snapshot_uuid)` is ready (one
  active per tenant, no-op when already active, outbox `snapshot.created` with
  `activated: true`). Only valid snapshots exist in the table.
- **TEN-05 (imports):** write records with `NetworkStore.create(..., source="import")`, then
  enqueue `snapshot.compile` with explicit `payload.settings` for a first snapshot.

## Aya 2: UI streams, dashboards, checks

- Stream with `fetch` (sends the cookie; `EventSource` cannot set `Last-Event-ID` on the
  first request) and the existing `SseParser` in `web/src/api/sse.ts`: remember the last
  `id`, reconnect with `Last-Event-ID` after a close that was not terminal. The server
  closes after `TRACE_SSE_MAX_DURATION_S` even mid-job; that is normal.
- Terminal event types: `SUCCEEDED`, `FAILED`, `CANCELLED`. Show `CANCEL_REQUESTED` as
  "stopping…": a running job ends at its next checkpoint.
- Grafana (`ops/observability/grafana/dashboards/`): `trace_jobs{queue,status}`,
  `trace_job_oldest_queued_seconds{queue}`, `trace_sse_streams`.
- Resilience tests (RES-*): the failure-injection payload of `smoke.echo`
  (`fail: retryable|permanent|crash`, `step_ms`) is available in development and test only.
