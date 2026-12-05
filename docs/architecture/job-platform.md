# Job platform as built (PLT-03 job API and worker runtime, PLT-02 repositories)

Owner: Wassim. Status: **implemented on `feat/v2-wassim-platform-jobs`, in review** (PR into
`develop`). Design rationale: [ADR 0005](../adr/0005-durable-jobs.md) and
[jobs-and-events.md](jobs-and-events.md). This page describes what the code does, with
paths; [the integration guide](../team/JOB_PLATFORM_GUIDE.md) shows how to use it.

| Piece | Path |
|---|---|
| Migration (network table, fair claim, reaper outbox, stats) | `backend/migrations/versions/0002_jobs_api_network.py` |
| Job store (state machine, idempotency, fencing, outbox) | `backend/app/jobs/store.py` |
| Handler registry, `JobContext`, error classes | `backend/app/jobs/handlers.py` |
| Worker process (lease heartbeat, timeout, shutdown) | `backend/app/jobs/worker.py` |
| `snapshot.compile` handler | `backend/app/jobs/snapshot_compile.py` |
| Network and snapshot repositories | `backend/app/platform/network_store.py`, `snapshot_store.py` |
| Request context (identity seam, membership, permission) | `backend/app/api/v2/context.py` |
| HTTP endpoints (jobs, events JSON/SSE, snapshots) and job metrics | `backend/app/api/v2/jobs_api.py` |
| Tests on real PostgreSQL (app role, forced RLS) | `backend/tests/platform/` |
| Benchmark | `scripts/bench_jobs.py` |

No new infrastructure: PostgreSQL is the queue, the event log and the outbox (ADR 0005). No
Redis, broker, Celery or Kubernetes.

## 1. Components

```mermaid
flowchart LR
  subgraph Browser
    UI[React UI]
  end
  subgraph API["API process (FastAPI)"]
    CTX[RequestContext<br/>identity + membership + permission]
    JA[jobs_api<br/>create / get / cancel / events]
    SSE[SSE stream<br/>short polls, no open transaction]
  end
  subgraph PG["PostgreSQL 16 (forced RLS)"]
    J[(jobs)]
    E[(job_events)]
    O[(outbox)]
    N[(network_records)]
    S[(snapshots)]
    F{{SECURITY DEFINER<br/>trace_claim_job<br/>trace_requeue_expired<br/>trace_job_stats}}
  end
  subgraph Workers["Worker processes (one job at a time each)"]
    WC[worker --queue cpu]
    WI[worker --queue io]
    HB[heartbeat thread]
  end
  UI -- "cookie trace_session" --> CTX --> JA
  JA -- "tenant_tx" --> J & E
  UI -- "Accept: text/event-stream<br/>Last-Event-ID" --> SSE -- "tenant_tx, per poll" --> E
  WC & WI -- "system_tx" --> F --> J
  WC -- "tenant_tx + fencing token" --> J & E & O
  WC -- "snapshot.compile, tenant_tx" --> N & S
  HB -- "lease renewal, cancel relay" --> J
```

## 2. Job state machine

```mermaid
stateDiagram-v2
  [*] --> queued: POST /jobs (202) — QUEUED event
  queued --> running: claim (SKIP LOCKED, tenant cap)<br/>attempt+1, fencing_token+1 — STARTED
  queued --> cancelled: cancel — CANCELLED
  running --> succeeded: result written with valid token — SUCCEEDED
  running --> queued: retryable error, attempts left<br/>or lease expired — RETRY_SCHEDULED
  running --> failed: permanent error / timeout / attempts exhausted<br/>/ lease expired on last attempt — FAILED
  running --> cancelled: cancel requested, next checkpoint<br/>or lease expired after cancel — CANCELLED
  succeeded --> [*]
  failed --> [*]
  cancelled --> [*]
```

A terminal state is never left: every worker write checks
`status = 'running' AND fencing_token = <claim token>` under `FOR UPDATE`, and every terminal
transition commits together with its event and its `job.completed` outbox row.
A cancel request that arrives after the result was written does not undo it: the job ends
`succeeded` with `cancel_requested = true`.

## 3. Create: idempotency and quota

```mermaid
sequenceDiagram
  participant C as Client
  participant A as API (tenant_tx)
  participant DB as jobs (UNIQUE tenant_id, idempotency_key)
  C->>A: POST /orgs/{org}/jobs {kind, payload, idempotency_key}
  A->>A: kind registered and allowed? (else 501)<br/>caller has endpoint + kind permission? (else 403)<br/>payload valid for the kind's model? (else 422)<br/>snapshot_hash owned by this tenant? (else 404)
  A->>DB: SELECT by key (same tenant via RLS)
  alt key exists, same kind + payload (jsonb) + max_attempts
    DB-->>A: existing job
    A-->>C: 200 existing JobView
  else key exists, different request
    A-->>C: 409 IDEMPOTENCY_CONFLICT {job_id}
  else new key
    A->>DB: advisory lock(tenant) + count active (else 429)
    A->>DB: INSERT … ON CONFLICT DO NOTHING + QUEUED event
    alt lost a concurrent race
      DB-->>A: no row → read the winner (blocks until it commits)
      A-->>C: 200 winner's JobView
    else inserted
      A-->>C: 202 new JobView
    end
  end
```

The payload is stored in canonical form (validated model dumped with defaults), so
`{"message": "x"}` and `{"message": "x", "steps": 2}` are the same request when `steps`
defaults to 2. Ten concurrent submits of one key create exactly one job and one event
(tested).

## 4. Claim, lease, heartbeat and fencing

```mermaid
sequenceDiagram
  participant W as Worker
  participant H as Heartbeat thread
  participant DB as PostgreSQL
  W->>DB: trace_requeue_expired() (every --reap-every s)
  W->>DB: trace_claim_job(queue, worker, lease, tenant_cap)
  DB-->>W: claim {job, tenant, attempt, fencing_token=N}
  W->>W: validate payload (INVALID_PAYLOAD, no retry)
  par handler runs
    W->>DB: progress(f) — fenced write + PROGRESS event; returns cancel flag
  and every lease/3
    H->>DB: heartbeat — fenced lease extension
    DB-->>H: cancel_requested? → signal handler (Cancelled at next checkpoint)
    Note over H: stops renewing after the job's time limit + one lease
  end
  W->>DB: succeed / fail(retryable → backoff 2^attempt s + ≤25 % jitter, max 5 min) / cancelled
  Note over DB: any write with token ≠ N → LeaseLost, nothing written
```

Errors: `RetryableError`, `OperationalError`, `TimeoutError`, `ConnectionError` are retried
while attempts remain; `PermanentError(code, msg)`, `JobTimeout` (`TIMEOUT`) and any other
exception (`HANDLER_ERROR`) are not, because a deterministic computation that raised once
raises again. Error messages stored on the job are the exception class name or the handler's
own message, never a stack trace or provider text.

## 5. SSE: replay, then live, without a gap

```mermaid
sequenceDiagram
  participant B as Browser (EventSource)
  participant A as API
  participant DB as job_events
  B->>A: GET …/events, Accept: text/event-stream, Last-Event-ID: k
  A->>A: authenticate + membership + analysis:read (each (re)connect)
  A->>DB: tenant_tx: status, events seq > k (≤ 500)  — 404 before streaming if not visible
  A-->>B: retry: 2000, then id: seq / event: job / data: JobEvent …
  loop until terminal, disconnect or max duration
    A->>A: sleep poll_s (no transaction open)
    A->>DB: tenant_tx: status, events seq > last sent
    A-->>B: new events, or ": keep-alive" after heartbeat_s idle
  end
  Note over A,DB: status is read before events in the same transaction, and a terminal<br/>status commits together with its terminal event, so when the stream sees a<br/>terminal status it has already read the last event.
  A-->>B: close (client reconnects with Last-Event-ID if not terminal)
```

Replay and live use the same query (`seq > last sent`), so there is no hand-over point at
which an event could be skipped or repeated. `seq` is allocated under the job's row lock and
committed with the state change, so `seq` is contiguous (tested: 1..N, no gap). The stream
never holds a database transaction while waiting. Limits: `TRACE_SSE_MAX_STREAMS` (200) per
process and `TRACE_SSE_MAX_STREAMS_PER_TENANT` (20) → 429; `TRACE_SSE_MAX_DURATION_S` (300)
forces a periodic reconnect, which re-checks authentication and membership. Tokens are never
accepted in the URL: identity comes only from the session cookie.

## 6. Crash recovery

```mermaid
sequenceDiagram
  participant W1 as Worker 1
  participant DB as PostgreSQL
  participant W2 as Worker 2
  W1->>DB: claim (token N, lease 30 s)
  Note over W1: process killed (SIGKILL / OOM / node loss)
  Note over DB: lease_expires_at passes
  W2->>DB: trace_requeue_expired()
  alt cancel was requested
    DB->>DB: cancelled + CANCELLED + outbox
  else attempts left
    DB->>DB: queued, run_after = now + 2^attempt — RETRY_SCHEDULED (LEASE_EXPIRED)
  else last attempt
    DB->>DB: failed LEASE_EXPIRED + FAILED + outbox
  end
  W2->>DB: claim (token N+1), runs from the start
  Note over W1: if W1 was only paused and wakes up, all its writes raise LeaseLost
```

Verified with real processes (`tests/platform/test_worker_process.py`): SIGKILL mid-job →
another worker finishes it on attempt 2; SIGTERM → the worker finishes its current job, logs
`worker.stopped` and exits 0. Compose gives workers `stop_grace_period: 60s`.

## 7. Request context and tenant isolation

```mermaid
flowchart TD
  R[Request /api/v2/orgs/{org_id}/…] --> F{TRACE_FEATURE_API_V2<br/>and TRACE_DATABASE_URL?}
  F -- no --> D503[503 DISABLED]
  F -- yes --> I{IdentityPort.authenticate<br/>cookie trace_session}
  I -- production: OidcIdentity --> N501[501 NOT_IMPLEMENTED TEN-02]
  I -- dev/test + TRACE_DEV_AUTH: dev.&lt;uuid&gt; --> P[Principal]
  I -- missing / malformed --> U401[401]
  P --> M{membership in org_id?<br/>read inside tenant_tx org_id}
  M -- no / org_id not a UUID --> N404[404 — existence not revealed]
  M -- yes --> Q{permission held?}
  Q -- no --> F403[403 FORBIDDEN]
  Q -- yes --> T[TenantContext → every repository call runs in tenant_tx]
  T --> RLS[(FORCE ROW LEVEL SECURITY<br/>other tenants' rows invisible: 404)]
```

The path `org_id` is only a claim; the membership lookup is what makes it trusted. No header
(`X-Tenant-ID`, `Authorization`) and no query parameter selects a tenant or an identity
(tested). `TRACE_DEV_AUTH` is refused by settings validation when `TRACE_ENV=production`.
**This dependency is an interim seam**: TEN-02 (Aya 1) replaces `identity_for` with the OIDC/BFF
adapter; nothing else changes.

## 8. Network records → snapshot (PLT-02)

```mermaid
flowchart LR
  subgraph TEN-04 [Network CRUD API — TEN-04, Aya 1]
    CRUD[create / replace If-Match / delete]
  end
  CRUD --> NS[NetworkStore<br/>validates each record against its<br/>WorldSnapshotV2 item model<br/>optimistic version]
  NS --> NR[(network_records<br/>PK tenant, entity, record_id)]
  JOB[snapshot.compile job] --> SC[SnapshotStore.compile<br/>one consistent read of all records]
  NR --> SC
  SC --> V{validate_snapshot<br/>cross-record checks}
  V -- errors --> REP[job succeeds, valid=false<br/>full report, nothing stored]
  V -- valid --> H{content hash exists?}
  H -- yes --> DEDUP[created=false, same snapshot]
  H -- no --> INS[(snapshots, immutable<br/>+ outbox snapshot.created)]
  INS --> ACT[activate — TEN-06, Aya 1<br/>SnapshotStore.activate: one active per tenant]
```

`POST /snapshots` (body: only `idempotency_key`, as catalogued) recompiles with the settings
of the tenant's latest snapshot; the revision is bumped only if the content changed. The
first snapshot of a tenant needs explicit settings (id, name, epoch, horizon, `synthetic`),
which the catalogued body cannot carry: create it with `POST /jobs` (kind
`snapshot.compile`, `payload.settings`) or, later, an import (TEN-05). See
"Open points" below.

## Configuration

| Setting | Default | Meaning |
|---|---|---|
| `TRACE_DATABASE_URL` | unset | App-role URL; unset → v2 job/snapshot endpoints answer 503 |
| `TRACE_DEV_AUTH` | false | Test/dev-only cookie identity; forbidden in production |
| `TRACE_JOB_MAX_ACTIVE_PER_TENANT` | 50 | queued + running per organization (429 above) |
| `TRACE_SSE_POLL_S` / `_HEARTBEAT_S` / `_MAX_DURATION_S` | 0.5 / 15 / 300 | SSE timing |
| `TRACE_SSE_MAX_STREAMS` / `_PER_TENANT` | 200 / 20 | Open streams per API process |
| worker `--lease` / `TRACE_JOB_LEASE_S` | 30 | Lease seconds (heartbeat every lease/3) |
| worker `--tenant-cap` / `TRACE_JOB_TENANT_CAP` | 4 | Running jobs per tenant per queue |
| worker `--reap-every` | 5 | Seconds between lease-recovery passes |

## Observability

Full inventory, scrape targets and PromQL: [../observability/METRICS.md](../observability/METRICS.md)
(PLT-06). In short: the API's `/metrics` (with `TRACE_METRICS_ENABLED`) reports queue state
read from PostgreSQL at scrape time (`trace_jobs{queue,status}`,
`trace_job_oldest_queued_seconds{queue}`) and its own `trace_sse_streams`; each worker
process exposes its own counters (claims, outcomes, durations, queue wait, heartbeats) on
`TRACE_WORKER_METRICS_PORT`. Labels are closed sets; no tenant, job or user identifier
appears (tested). Workers log one JSON object per line (`worker.started`, `job.claimed`,
`job.finished` with outcome and duration, `job.lease_lost`, `worker.stopping`,
`worker.stopped`); the API logs `job.enqueued` with the request's correlation id; the
database URL is never logged (tested).

## Measured performance

`scripts/bench_jobs.py`, 500 jobs, PostgreSQL 16 in Docker on the developer's Mac
(Darwin x86_64, Python 3.12), 2026-12-05. Measurements on one machine, not guarantees.

| Operation | Result |
|---|---|
| Enqueue (new job: lookup, quota count, insert, event) | p50 13.9 ms, p95 23.5 ms |
| Idempotent replay | p50 5.7 ms, p95 9.9 ms |
| Execute `smoke.echo` (claim, STARTED, PROGRESS, SUCCEEDED, outbox), 1 worker thread | 40.7 jobs/s |
| Same, 4 worker threads | 87.2 jobs/s |

Real analysis jobs run for seconds, so queue overhead (~25 ms per job) is negligible for
TRACE's workloads. SSE latency is bounded by `TRACE_SSE_POLL_S` (0.5 s by default); this is
an *estimate* from the design, not a measurement.

## Known limits and open points

- **Contract gap (needs team decision):** `CompileSnapshot` carries only `idempotency_key`,
  so `POST /snapshots` cannot create a tenant's *first* snapshot. Proposal: add optional
  `settings` to `CompileSnapshot` through the change process; until then the first snapshot
  goes through `POST /jobs`.
- **Idempotency scope:** the migration enforces `UNIQUE (tenant_id, idempotency_key)`;
  [data-model.md](data-model.md) describes `(tenant_id, kind, idempotency_key)`. Reusing a key
  for another kind is a 409 conflict (decision D-24). No schema change was made.
- **Per-tenant cap** is checked without locking the counted rows: concurrent claims can
  exceed it by at most (workers − 1). It is a fairness bound, not a quota.
- **SSE stream accounting is per API process.** With several API replicas the effective
  limit is the per-process limit × replicas.
- LISTEN/NOTIFY is not used yet (ADR 0005 allows it as a wake-up hint); workers poll every
  `--poll` s (1 s) when idle, streams every `TRACE_SSE_POLL_S`.
- The outbox relay (PLT-04) runs on the io worker and delivers `job.completed`,
  `snapshot.created` and `decision.approved` rows to the registered consumers (built in: the
  audit fan-out); see [jobs-and-events.md](jobs-and-events.md#relay-as-implemented-plt-04).
- Identity is an interim seam until TEN-02; production refuses every request with 501.
