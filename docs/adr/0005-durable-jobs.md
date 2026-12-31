# ADR 0005 — Durable jobs on PostgreSQL leases

- Status: Accepted
- Date: 2026-12-05
- Details: [architecture/jobs-and-events.md](../architecture/jobs-and-events.md)

## Context

Runs, scans, robustness grids, imports, snapshot compilation, LLM calls and notifications
must survive process restarts, be retried safely and be cancellable. Today runs are
asyncio tasks inside the API process; the SQLite demo store fails interrupted runs at
startup, which is correct for the demo but not durable execution.

Business writes and job creation often belong together: "approve decision" must also enqueue
notifications; "commit import" must also enqueue snapshot compilation. If the job store is a
different system from the business database, both writes cannot be in one transaction.

Expected load is modest. Even ambitious telemetry estimates for TRACE (hundreds of tenants,
one position per vehicle every 30–60 s) stay in the hundreds of messages per second, and
most of those are rows, not jobs. These are estimates from the independent review, not
measurements.

## Decision

1. **Jobs live in PostgreSQL** and are claimed with `SELECT … FOR UPDATE SKIP LOCKED`.
2. A claim grants a **lease** (`lease_until`) with a **heartbeat** and a **fencing token**
   that increases on every claim. Every write by a worker is conditional on its token, so a
   worker whose lease expired cannot overwrite the new owner's work.
3. Lifecycle: `queued → running → succeeded | failed | cancelled`. Retries are **bounded**
   with backoff; invalid input fails immediately without retry. Expired leases are recovered
   by a reaper (orphan recovery). Cancellation is cooperative.
4. **Idempotency key** per job, unique per tenant and operation.
5. Two queues, `cpu` and `io`, served by separate worker pools
   (`python -m app.jobs.worker --queue cpu|io`, [ADR 0004](0004-modular-monolith-and-workers.md)).
   Claiming applies per-tenant concurrency caps so one tenant cannot starve others.
6. Progress events per job carry a monotonically increasing `seq`; SSE streams are
   resumable with `Last-Event-ID`.
7. Events coupled to state changes go through a **transactional outbox** in the same
   database; consumers are idempotent. No exactly-once external side effect is claimed.
8. LLM calls use **durable reservations** against a persistent global quota, and their
   outputs are stored so a retry or replay never calls the model again for a completed step.

Implementation lives in `backend/app/jobs/` and `backend/migrations/` (foundation branch,
in progress). The anonymous demo keeps its existing SQLite run handling.

## Consequences

- Job creation is transactional with the business write: no dual-write window.
- One stateful system (PostgreSQL) to back up, monitor and secure.
- Claim throughput is bounded by PostgreSQL; polling adds small latency (mitigated by
  `LISTEN/NOTIFY` as a wake-up hint, never as the source of truth).
- Job and event tables need retention and indexes on `(queue, status, run_after)`.
- Workers must be written to be safe to retry: pure computations retry freely; any external
  side effect must be recorded before the next step.

## Alternatives rejected

| Alternative | Why rejected |
|---|---|
| Redis broker (Dramatiq, arq, RQ, Celery on Redis) | A second stateful system to run and back up; loses the transactional enqueue with business writes, so an outbox would still be needed in PostgreSQL. The independent review had proposed Redis for the queue; this ADR deliberately does not adopt it |
| Celery | Same broker cost, heavy configuration, weak typing for the gain |
| Kafka | Built for partitioned logs at very high volume and many independent consumers; TRACE has a few consumers and modest volume; no free hosting fits |
| Temporal / durable workflow servers | Server cluster to operate; current jobs are bounded and short |
| Keep in-process asyncio tasks | Not durable, blocks scaling beyond one API process |

## Adoption triggers for a broker

Re-open this decision, with measurements, when either holds:

- sustained job claims above roughly **200 per second**, or claim latency that indexes and
  partitioning cannot keep within target; or
- a need for **cross-service fan-out** (another deployable or an external partner must
  consume TRACE events durably).

Even then, PostgreSQL remains the system of record for job status and the outbox remains
the hand-off point.
