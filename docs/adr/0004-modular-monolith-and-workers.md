# ADR 0004 — Modular monolith with independently scalable workers

- Status: Accepted
- Date: 2026-12-05
- Extends: `0001-modular-monolith-gemini-free-tier.md` (sprint record). That record's
  "no PostgreSQL, Redis, …" applies to the anonymous demo only; the platform track uses
  PostgreSQL (this ADR and [ADR 0005](0005-durable-jobs.md)).

## Context

Today TRACE is one FastAPI process with in-process asyncio tasks per run and a SQLite store.
The workloads of the target product differ sharply:

| Workload | Shape |
|---|---|
| CRUD, imports, UI reads | small, transactional, per tenant |
| Simulation, search, N-1 scans, robustness grids | CPU-bound, pure, parallel, seconds to minutes |
| LLM calls, provider calls, file parsing | I/O-bound, quota-bound |
| Notifications, outbox relay | I/O-bound, small |

Only the CPU-bound computation needs horizontal scaling. Four equal contributors own modules,
not services. Running simulations inside the API process blocks it and loses work on restart.

## Decision

1. **One codebase, one image, two process types.**
   - API: `uvicorn app.main:app` (FastAPI) — HTTP, SSE, authentication, short transactions.
   - Worker: `python -m app.jobs.worker --queue cpu|io` — claims durable jobs
     ([ADR 0005](0005-durable-jobs.md)). `cpu` workers run engine, recovery and scans;
     `io` workers run LLM calls, imports, provider fetches and the outbox relay. Each pool
     scales independently.
2. **PostgreSQL is authoritative**, accessed with SQLAlchemy 2; schema changes through
   Alembic (`backend/migrations/`). The existing SQLite store remains **only** for the
   anonymous demo.
3. **Module boundaries inside the monolith** (target package names; paths that do not exist
   yet are marked designed in [architecture/capability-map.md](../architecture/capability-map.md)):
   `identity`, `network`, `ingestion`, `snapshots`, `engine`, `recovery`, `agents`, `jobs`
   (runs), `decisions`, `notifications`, `integrations` (geo, fuel), `observability`.
4. **Dependency rules**, enforced by tests in `backend/tests/architecture/`:
   - `engine` imports no database, HTTP, LLM or filesystem code; it reads a snapshot and
     returns results.
   - `recovery` is pure over `EnginePort` (`backend/app/recovery/ports.py`, frozen v1).
   - `agents` never write operational records; they return typed proposals.
   - integration adapters write operational records, never snapshots or engine input.
   - a module never reads another module's tables; it calls that module's Python interface.
5. Communication between modules is in-process function calls plus durable jobs and outbox
   events. No network RPC between modules.

## Consequences

- One deployable image keeps operations small; the worker split removes the CPU blocking
  and the lost-work-on-restart problem of in-process tasks.
- Boundaries depend on discipline plus the architecture tests; a violation fails CI.
- A future extraction (engine as a stateless "simulate this snapshot" service, telemetry
  ingestion) is possible along existing seams (`EnginePort`, adapter ports) without
  redesign.
- Two persistence back-ends exist for a while (SQLite demo, PostgreSQL platform). The
  demo code path must not import the platform persistence and vice versa.

## Alternatives rejected

| Alternative | Why rejected | Adoption trigger |
|---|---|---|
| Keep in-process tasks only | Blocks the API, loses work on restart, prevents more than one API instance | — |
| Selective microservices | Adds network failure modes and deployment work without a measured need | A module shows a different scaling or security profile under measured load, or a customer requires the engine on-premises |
| Full event-driven microservices | Ownership by four people does not map to 8–15 services | Several independent teams with separate release cadences |
| Kubernetes | Compose and a PaaS cover dev, pilot and early SaaS | Several services with independent autoscaling and someone available to operate a cluster |
| Neo4j or another graph database | The dependency graph is derived per run from the snapshot | A required query cannot be answered from the snapshot-derived graph within agreed latency, measured |
| Temporal | The job table covers bounded, retryable jobs | Runs become multi-step human-in-the-loop workflows spanning hours or days that the job table cannot express |
| LangGraph | The orchestrator is a small explicit state machine with persistence in the jobs tables | The orchestration needs branching and checkpointing beyond that state machine, measured on real flows |
| Mandatory RAG / vector database | Operational facts belong in SQL | Customers upload unstructured documents (procedures, contracts) that must be searched; start with pgvector in the same PostgreSQL |

## Revisit criteria

- CPU workers cannot keep queue age within an agreed target at the expected tenant count.
- A module's release cadence or security boundary diverges from the rest.
