# Jobs, events, approval and audit

Status: PostgreSQL job store and worker are **foundation (in progress)** in
`backend/app/jobs/` and `backend/migrations/`. The **outbox relay with idempotent consumers
is implemented, in review (PLT-04)**: `backend/app/jobs/outbox.py`, migration
`0005_outbox_relay`. Notification delivery and the re-assessment consumer are **designed, not
implemented**. Decision record: [ADR 0005](../adr/0005-durable-jobs.md).

The anonymous demo keeps its current run handling (in-process tasks, SQLite, interrupted
runs failed at startup, atomic admission). This page describes the platform track.

## Job lifecycle

```mermaid
flowchart LR
  queued -->|"claim: lease + fencing token"| running
  running -->|"result written with valid token"| succeeded
  running -->|"non-retryable error or attempts exhausted"| failed
  running -->|"retryable error: backoff"| queued
  running -->|"lease expired: reaper"| queued
  queued -->|"cancel"| cancelled
  running -->|"cancel requested, worker stops at checkpoint"| cancelled
```

| Field | Meaning |
|---|---|
| `tenant_id` | Mandatory; the worker sets `SET LOCAL app.tenant_id` from it |
| `queue` | `cpu` (engine, recovery, scans) or `io` (LLM, imports, providers, outbox relay) |
| `kind`, `payload` | Typed job request; payload references a snapshot hash, never raw tenant data copies |
| `idempotency_key` | Unique per tenant: `UNIQUE (tenant_id, idempotency_key)` (as migrated). A repeated submit of the same request returns the existing job (200); the same key with a different kind, payload or `max_attempts` is a 409 conflict (decision D-24) |
| `attempts`, `max_attempts` | Bounded retries (default small, for example 3) |
| `run_after` | Earliest next claim; used for backoff |
| `lease_owner`, `lease_until` | Current worker and lease expiry |
| `fencing_token` | Incremented on every claim |
| `cancel_requested_at` | Set by a cancel request |
| `error_code`, `error_detail` | Final failure reason, without secrets or free text |

### Claim, lease and fencing

```sql
WITH next AS (
  SELECT id FROM job
  WHERE queue = :queue AND status = 'queued' AND run_after <= now()
    AND tenant_id NOT IN (SELECT tenant_id FROM tenants_at_running_cap)
  ORDER BY priority, run_after, id
  FOR UPDATE SKIP LOCKED
  LIMIT 1
)
UPDATE job SET status = 'running', lease_owner = :worker,
       lease_until = now() + :lease, fencing_token = fencing_token + 1,
       attempts = attempts + 1
FROM next WHERE job.id = next.id
RETURNING job.id, job.tenant_id, job.fencing_token;
```

The query is illustrative; the claim must work under forced RLS without giving `trace_app`
`BYPASSRLS` (see [security-tenancy.md](security-tenancy.md#transaction-scoped-tenant-context)).

- **Heartbeat:** the worker extends `lease_until` at a fraction of the lease (for example
  every third) while it runs.
- **Fencing:** every write by the worker (progress event, result, status) includes
  `WHERE id = :id AND fencing_token = :token`. Zero rows updated means the lease was lost;
  the worker stops without writing anything else.
- **Orphan recovery:** a reaper returns `running` jobs with an expired lease to `queued`
  (if attempts remain) or marks them `failed` with `LEASE_EXPIRED`.
- **Retries:** only for retryable errors (timeouts, transient provider or database errors),
  with exponential backoff and jitter, never unlimited. Invalid input, validation failures
  and permission errors fail at once.
- **Timeouts:** each job kind has a maximum run time; exceeding it fails the attempt.
- **Cancellation** is cooperative: a queued job is cancelled immediately; a running job
  checks `cancel_requested_at` at checkpoints (between search iterations, between pipeline
  steps) and ends as `cancelled`, keeping events written so far.

### Queues and fairness

- Separate worker pools: `python -m app.jobs.worker --queue cpu` and `--queue io`. CPU work
  never waits behind slow I/O and vice versa.
- **Tenant fairness:** a per-tenant cap on running jobs per queue; tenants at their cap are
  skipped at claim time, so one tenant cannot starve others. A global cap per queue limits
  total concurrency.
- Pure computations (engine, recovery, scans) are safe to retry. Steps with external side
  effects record their result before the next step, so a retry resumes after them.

### LLM calls: reservations and quota

1. Before a model call, the worker writes a **reservation** row (job, step, model) and
   atomically consumes one unit of the **persistent global daily quota**
   (`UPDATE … SET used = used + 1 WHERE day = :d AND used < limit RETURNING …`). No unit, no
   call: the job continues in deterministic mode and emits a degraded event.
2. After the call, the raw output and the validated typed proposal are stored on the
   reservation.
3. If the worker crashes after the call was sent, the outcome is unknown. The reservation
   counts as spent and the step is **not** retried blindly; the job continues
   deterministically. This ambiguity is accepted and visible, never hidden.
4. Replays use stored outputs and never call the model ([snapshot-v2.md](snapshot-v2.md#deterministic-replay)).

The v1 demo already persists its daily LLM budget in SQLite; the platform moves the quota to
PostgreSQL with the same semantics.

## Progress events and resumable SSE

- `job_event (job_id, seq, type, payload, created_at)` with `UNIQUE (job_id, seq)`. `seq`
  increases monotonically per job and is written under the fencing token.
- SSE: each message carries `id: <seq>`. A client reconnecting with `Last-Event-ID: N`
  receives every event with `seq > N`, then the live tail. Periodic comment lines keep the
  connection alive. The stream closes after the terminal event (`succeeded`, `failed`,
  `cancelled`).
- JSON fallback: `GET …/events?after_seq=N` returns the same events (as in v1).
- Opening or resuming a stream re-checks authentication, membership and permission.

## Transactional outbox

```mermaid
flowchart LR
  tx["Business transaction<br/>(approve, import commit, ...)"] -->|"same COMMIT"| ob[("outbox_event")]
  ob --> relay["Relay on io worker<br/>FOR UPDATE SKIP LOCKED"]
  relay --> c1["Snapshot compiler"]
  relay --> c2["Notification sender"]
  relay --> c3["Re-assessment of approved plans"]
  relay --> c4["Metrics and audit fan-out"]
```

- An event is inserted in the **same transaction** as the state change it describes. No
  dual write. Producers today: job terminal transitions and the lease reaper
  (`job.completed`), snapshot create and activate (`snapshot.created`), decision approval
  (`decision.approved`). A rolled-back producer leaves no event.
- **Consumers are idempotent:** each records `(consumer, event_id)` in the same transaction
  as its effect, and skips events it has already processed. Delivery is at least once;
  **no exactly-once external side effect is claimed**.
- Every event carries `tenant_id`, `event_id` and `occurred_at` (the row's `created_at`);
  `correlation_id` is present when the producer put one in the payload (today only
  `decision.approved`).
- Historical replays and re-simulations never emit external notifications.

### Relay as implemented (PLT-04)

Code: `backend/app/jobs/outbox.py`; migration `0005_outbox_relay`; tests
`backend/tests/platform/test_outbox_relay.py` (real PostgreSQL, app role, forced RLS).

**Row states.** A row is *pending* (`published_at` and `failed_at` NULL), *published*
(`published_at` set) or *failed*, the dead letter (`failed_at` set, `last_error` =
`<consumer>:<CODE>`). A CHECK forbids both. `event_id` (uuid, unique) is taken from
`payload.event_id` when the producer supplies one (trigger), otherwise generated.

**Where it runs.** The io worker (`python -m app.jobs.worker --queue io`) runs the relay as a
periodic step of its loop: every `--relay-every` s (1 s) one batch of at most
`TRACE_OUTBOX_BATCH` (50) events, then its usual job claim; every `--prune-every` s (600 s)
the retention prune. The cpu worker never relays. `--no-relay` or `TRACE_OUTBOX_RELAY=0`
switches it off. A periodic step was chosen over a job kind: a relay job would need a new
`JobKind` (a shared contract), a self-re-enqueueing schedule and a job row per tick, for no
gain in safety. Consequence: while an io worker runs a long job its relay waits; run more io
workers (relays coordinate through the database) if delivery latency matters.

**Claim.** `trace_claim_outbox(worker, lease_s, limit, max_attempts)`, a SECURITY DEFINER
function owned by the migration role (the only cross-tenant path, like `trace_claim_job`):

1. rows whose lease expired on their last allowed attempt go to the dead letter
   (`relay:LEASE_EXPIRED`), so a poison event that kills the relay cannot loop forever;
2. up to `limit` rows that are pending, due (`next_attempt_at <= now()`), not leased (or
   lease expired) and below `max_attempts` are locked `FOR UPDATE SKIP LOCKED`, ordered by
   `(next_attempt_at, id)`, and get `attempts + 1`, a lease (`TRACE_OUTBOX_LEASE_S`, 30 s)
   and `claim_token + 1`.

Attempts are counted at claim, so crashes consume attempts too.

**Delivery** of one event is one `tenant_tx` for the event's tenant, as `trace_app`:

1. fence: `SELECT … WHERE id AND claim_token = <ours> AND pending FOR UPDATE`. No row means
   the lease expired and another relay re-claimed it (or it is already done): nothing is
   written (`lease_lost`). The row lock also keeps a re-claim out while delivery runs.
2. each consumer of the topic (sorted by name) runs in a savepoint: `INSERT INTO
   outbox_consumed … ON CONFLICT DO NOTHING`; only if the row was new, the effect. A failing
   consumer rolls back its own savepoint; siblings keep their effect and are skipped on
   redelivery.
3. all consumers succeeded → `published_at = now()`. A failure with attempts left →
   `next_attempt_at = now() + backoff`, lease cleared, `last_error` set. No attempt left, or a
   `ConsumerError(retryable=False)` → `failed_at` (dead letter).

The effects, the consumer records and the state change of the row commit together. A topic
with no consumer is published at once.

**Backoff.** `backoff_seconds(attempt)` from the job store: `2^attempt` s plus up to 25 %
jitter, capped at 300 s (attempt 1: 2–2.5 s, 2: 4–5 s, …, 7: 128–160 s). With the default
`TRACE_OUTBOX_MAX_ATTEMPTS` = 8 an always-failing event reaches the dead letter after about
4–5 minutes of retries. Bounds: 1–20 attempts.

**Guarantees and non-guarantees.**

- At least once per (event, consumer): an event stays pending until a delivery transaction
  commits; a relay that dies mid-delivery leaves its lease to expire and the row is claimed
  again.
- Effects in the database are applied once per (consumer, event) because the dedupe row
  commits with them. An external side effect (e-mail, HTTP) cannot be covered by that
  transaction: such a consumer should enqueue an io job in its transaction (idempotency key
  derived from the event id) and let the job record its outcome. **Not exactly once.**
- Concurrent relays never deliver the same row at the same time (SKIP LOCKED + lease + row
  lock during delivery), and a stale relay cannot mark a row (claim-token fencing).
- **No ordering guarantee**, not even per tenant: retries, dead letters and concurrent relays
  reorder delivery. Consumers re-read current state from the ids in the payload.
- Error columns hold codes only (`<consumer>:<CODE>`), never exception text.

**Consumers.** Registered in process with `register_consumer(Consumer(name, topics,
handle))`; `handle(conn, event)` runs inside the event's `tenant_tx` and must write only
through `conn`. Built in: `audit.fan-out` (`job.completed`, `snapshot.created` → one
hash-chained `audit_log` entry `event.<topic>`, actor `system:outbox`; `decision.approved`
already has its audit entry from the approval transaction). Snapshot compilation,
notifications and re-assessment are not consumers yet (owned by other tickets). Never rename
a consumer that has run in production: its name is its dedupe key.

**Isolation.** `outbox_consumed` is a tenant table (RLS ENABLE + FORCE, tenant policy);
`trace_app` has `SELECT, INSERT` only on it. Its rows are deleted with their outbox row
(FK `ON DELETE CASCADE`). Without tenant context the app role sees no outbox or consumer row.

### Operator note

- **Watch:** `/metrics` (opt-in) exposes `trace_outbox_events{state="pending|published|failed"}`
  and `trace_outbox_oldest_seconds{state=…}` from `trace_outbox_stats()` (no tenant ids).
  A growing `pending` age means no io worker relays; any `failed` count needs a look.
  Worker logs (JSON) carry `outbox.relayed`, `outbox.retry`, `outbox.dead`,
  `outbox.lease_lost` and `outbox.pruned` with event id, topic, attempt and error code.
- **Inspect the dead letter** (migration role): `SELECT id, event_id, topic, attempts,
  last_error, failed_at FROM outbox WHERE failed_at IS NOT NULL ORDER BY failed_at;`
- **Re-drive** after fixing the cause (migration role): `UPDATE outbox SET failed_at = NULL,
  attempts = 0, last_error = NULL, next_attempt_at = now() WHERE event_id = '<id>';`
  Consumers that already succeeded skip it (dedupe rows are kept).
- **Settings** (io worker environment): `TRACE_OUTBOX_RELAY` (1), `TRACE_OUTBOX_BATCH` (50),
  `TRACE_OUTBOX_LEASE_S` (30), `TRACE_OUTBOX_MAX_ATTEMPTS` (8), `TRACE_OUTBOX_RETENTION_S`
  (604800 = 7 days), `TRACE_OUTBOX_PRUNE_BATCH` (1000); flags `--relay-every`,
  `--prune-every`, `--no-relay`.

### Event types

| Event | Emitted when | Typical consumers |
|---|---|---|
| `snapshot.created` | A compiled snapshot is stored (and when activated) | Scheduled scans, staleness check of open plans |
| `incident.reported` | An incident is reported or confirmed | Analysis job creation, notifications |
| `job.completed` | A job reaches `succeeded`, `failed` or `cancelled` | UI notifications, metrics |
| `decision.approved` | An approval transaction commits | Notifications, acknowledgement links, audit fan-out |
| `plan.invalidated` | A newer snapshot or event breaks an approved or pending plan | Re-assessment job, dispatcher alert |
| `execution.updated` | Acknowledgement, dispatch status or outcome changes | Decision record, outcome tracking |

## Atomic approval

One transaction, as `trace_app` with `SET LOCAL app.tenant_id`:

1. Lock the plan (`SELECT … FOR UPDATE`) and check it is still `proposed`.
2. Check permission `decision:approve`, site scope (every site the plan touches) and
   `cost_minor ≤ approval_limit_minor`.
3. Check freshness: the plan's snapshot is still the tenant's active snapshot, or no entity
   the plan touches changed since; no affected leg is frozen (`executing` or `done`).
4. If any check fails, roll back. Staleness answers **`409 Conflict`** (`STALE_PLAN`); the
   client offers re-assessment. Nothing is overwritten.
5. Otherwise insert the decision record (plan, snapshot hash, approver, justification or
   override reason), the audit entry and the `decision.approved` outbox event, then commit.

Approvals accept an `Idempotency-Key`; a repeated request returns the first result.
Approval, dispatch status, acknowledgement and actual outcome are stored separately.
TRACE never pushes changes into a customer's dispatch system except through an explicit,
authorised adapter with recorded delivery.

## Audit log

- `audit_entry` is **append-only**: `trace_app` has `INSERT` and `SELECT` only; no `UPDATE`
  or `DELETE`. Entries record actor, tenant, action, object reference, before and after
  hashes, correlation id and time.
- Optional **hash chain** per tenant: `entry_hash = sha256(prev_hash || canonical(entry))`.
  Verification recomputes the chain and reports the first broken link.
- The chain makes changes **tamper-evident**: modification is detectable, especially when
  the latest hash is also stored outside the database. It does not prevent a database
  owner from rewriting the whole chain. TRACE describes it only as tamper-evident.

## Retention

Job events and published outbox rows are pruned after a configurable period; jobs,
snapshots and LLM outputs referenced by a decision record are kept as long as the decision.

As implemented (PLT-04): the io worker's relay calls `trace_prune_outbox(older_than_s, limit)`
every `--prune-every` s, in batches of `TRACE_OUTBOX_PRUNE_BATCH`, deleting **published**
rows whose `published_at` is older than `TRACE_OUTBOX_RETENTION_S` (7 days by default) and,
by cascade, their `outbox_consumed` rows. Pending and dead-letter rows are never pruned.
Job event pruning is not implemented yet.
