# 09 — Part VIII: architecture style, service boundaries, events, consistency

## 1. The workload decides the architecture

What TRACE actually does, by load type:

| Workload | Shape | Scaling need |
|---|---|---|
| CRUD + imports (operational records) | Small, transactional, per tenant | Trivial at SMB/mid-market scale |
| Simulation & search (runs, N-1 scans, robust grids) | **CPU-bound, pure, embarrassingly parallel**, seconds to minutes | **The only real scaling axis** → worker processes |
| LLM calls | I/O-bound, quota-bound (shared free/paid quota per deployment) | Global rate limiting, not throughput |
| Telemetry ingestion (positions, status) | Streaming, bursty, append-only | Moderate: 1 position / vehicle / 30–60 s → 200 vehicles ≈ 3–7 msg/s per tenant |
| UI reads + run progress | Read-heavy, small | Trivial |

Even 100 tenants × 200 vehicles at one position per 30 s is ≈ 670 msg/s — comfortably handled
by PostgreSQL + a simple queue. This is the core argument against Kafka for TRACE.

## 2. Options compared

| | Modular monolith (today) | **Monolith + distributed workers** | Selective microservices | Full event-driven microservices |
|---|---|---|---|---|
| Deployables | 1 | API + worker(s) (same codebase, same image) | API, engine-workers, ingestion, identity | 8–15 services + broker |
| Fixes CPU isolation of simulation | No (in-process tasks, A1) | **Yes** | Yes | Yes |
| Consistency | One DB transaction | One DB; jobs via outbox/queue | Cross-service sagas begin | Eventual everywhere |
| Ops burden for 4 people | Minimal | Low | Medium-high | Very high |
| Team fit (4 equal owners by module) | Good | **Good — module ownership stays, deployables don't multiply** | Ownership ≠ service boundaries (Conway mismatch for 4 people) | Poor |
| When justified | Demo / pilot | **Pilot → hundreds of tenants** | Different scaling/security profiles proven by load (e.g. ingestion at very high volume, an on-prem engine for an enterprise customer) | Many teams, independent release cadences, very high event volume |

**Definitive choice: modular monolith + separate worker processes (same image), PostgreSQL,
Redis only for queue/rate-limit/cache.** Extract a service only when a measured need appears;
the first candidates would be (1) telemetry ingestion and (2) the engine as a stateless
"simulate this snapshot" service — both already have clean seams (`EnginePort`, connector
adapters).

## 3. Module (not service) boundaries

| Module | Owns data | Talks to |
|---|---|---|
| `identity` (tenants, users, roles) | tenants, memberships, role permissions | everyone via `TenantContext` |
| `network` (operational records) | sites, vehicles, drivers, trips, legs, consignments, contracts | `snapshots` (compile) |
| `ingestion` (imports, connectors) | import profiles, raw files, connector state | writes `network` records only |
| `snapshots` | WorldSnapshot store (immutable) | read by `engine`, `decisions` |
| `engine` (existing, pure) | none | snapshot in → results out (`EnginePort`) |
| `recovery` (search, ranking, scans, robustness) | none (pure over engine) | `engine` |
| `agents` (intake, strategist, explainer) | none | `recovery` tools, LLM port |
| `runs` (jobs, progress, events) | runs, run events, scenarios | `agents`, `recovery`, queue |
| `decisions` (approval, ledger, outcomes) | decisions, audit, execution records | `runs`, `notifications` |
| `notifications` | outbox, delivery log | email/SMS/push providers |

Rule: a module never reads another module's tables; it calls its Python interface. That keeps
future extraction possible without paying distributed costs now.

## 4. Kafka — critical assessment

| Kafka strength | Does TRACE need it? |
|---|---|
| Millions of msgs/s, partitioned durable log | No: ≈ hundreds of msgs/s at ambitious scale |
| Many independent consumers replaying history | Not yet: 2–3 consumers (snapshot compiler, incident rules, audit) |
| Cross-team decoupling | 4 people, one codebase |
| Event sourcing of the whole domain | Snapshots + append-only audit give replay where it matters (decisions) |

Cost: brokers (or a managed service), schema registry, consumer-group ops, exactly-once
semantics caveats, local dev weight, and no free hosting tier that fits. **Verdict: rejected
for now.** Revisit when telemetry ingestion exceeds what Postgres + Redis Streams comfortably
handle, or when external partners need a durable event feed. If an event log is needed earlier,
**Redis Streams** or Postgres `LISTEN/NOTIFY` + an outbox table cover it.

## 5. Background execution

| Option | Fit |
|---|---|
| In-process asyncio tasks (today) | Demo only; loses work on restart (A1); blocks scaling to >1 API instance |
| **Postgres-backed job table** (e.g. `SELECT … FOR UPDATE SKIP LOCKED`) or a light queue (arq / Dramatiq / RQ on Redis) | **Recommended first step**: durable, simple, idempotent jobs |
| Celery | Works, but heavy configuration and weaker typing for little gain over Dramatiq/arq at this scale |
| Temporal / DBOS durable workflows | Valuable if runs become long, multi-step, human-in-the-loop workflows spanning hours (approval → execution tracking). Phase 3 candidate, not before |

Job design: `job(id, tenant_id, kind, payload{snapshot_hash, incident, budget}, idempotency_key,
attempts, max_attempts=3, status, lease_until)`. Simulation jobs are pure → safe to retry.
LLM steps are the only non-idempotent cost → record each call's result in the run before
moving on, so a retry resumes after it instead of re-calling the model.

## 6. Consistency and the transactional outbox

Everything that must happen "because the DB changed" goes through an **outbox**:

```
BEGIN
  INSERT decision …            -- business change
  INSERT outbox(event='decision.approved', tenant_id, payload, created_at)
COMMIT
relay (worker): SELECT … FROM outbox WHERE sent_at IS NULL FOR UPDATE SKIP LOCKED
                → enqueue notification / snapshot recompile / audit fan-out → mark sent
```
Consumers are idempotent (event id). This gives at-least-once delivery without a broker and
without dual-write bugs.

## 7. Snapshot synchronisation

- Operational changes (import, CRUD, telemetry status) write records + outbox
  `network.changed(tenant, watermark)`.
- A compiler job debounces (e.g. 30 s) and produces a new snapshot hash when the content
  changed.
- **Runs always pin the latest snapshot at start**; if a newer snapshot appears during a run,
  the UI shows "plan computed on data as of 10:42 — 3 changes since" and offers re-run. No run
  ever mixes two snapshots.
- Approval checks staleness: approving a plan computed on snapshot S when the current snapshot
  S′ changes an entity the plan touches → `409 STALE` (the P1 approve contract already
  anticipates `409 if stale`).

## 8. Real-time telemetry

```
telematics vendor (webhook or poll) → ingestion adapter (per tenant creds)
  → positions table (time-partitioned, retention 30–90 days, GDPR) + latest_position cache
  → rules job every N s: ETA drift vs plan > threshold? reefer temp out of range?
      → proposed Incident (status PROPOSED) → dispatcher confirms → run
```
No streaming platform is needed; a partitioned Postgres table (or TimescaleDB if retention
queries get heavy) is enough. UI updates via the existing SSE mechanism.
