# TRACE architecture (target and current)

TRACE is a multi-tenant logistics resilience and decision-intelligence layer for networked
road freight: cross-dock and groupage first, cold chain and pharma as extensions. It is not
an ERP or a TMS. Value loop: **Prevent → Recover → Adapt**. Principle: AI proposes,
algorithms simulate, constraints verify, evidence explains, humans decide.

This folder describes the **target architecture** decided in [../adr/](../adr/README.md)
and states exactly what exists today. The v1 description of the running demo is
[../architecture.md](../architecture.md); the v1 API is [../api-contracts.md](../api-contracts.md).

| Document | Content |
|---|---|
| [capability-map.md](capability-map.md) | Capabilities, packages, frontend features, owners, status |
| [data-model.md](data-model.md) | Tenant entities (ERD) and units/time/money conventions |
| [security-tenancy.md](security-tenancy.md) | RLS, database roles, RBAC, negative tests |
| [jobs-and-events.md](jobs-and-events.md) | Job lifecycle, leases, SSE, outbox, approval, audit |
| [job-platform.md](job-platform.md) | Job API, worker runtime, SSE and network/snapshot repositories as built (PLT-03, PLT-02) |
| [analyses.md](analyses.md) | Incidents and recover analyses on the worker as built (ENG-05): flows, data model, failure handling, measurements, limits |
| [decisions.md](decisions.md) | Decision approval as built (ENG-06): fresh-state revalidation, locks, invariants, audit and outbox, authorization, measurements |
| [snapshot-v2.md](snapshot-v2.md) | WorldSnapshotV2, hashing, v1 adapter, cache keys, replay |
| [integrations.md](integrations.md) | Fuel and geo providers as built (PLT-09): licence per source, FIXTURE values, status, persistence status, limits |

Status labels used everywhere in this folder:

- **Implemented** — on the current branch, tested, usable.
- **Foundation (in progress)** — being built on the foundation branch at the cited path;
  check the code before relying on it.
- **Designed, not implemented** — decided in an ADR; no working code.

## System context (C4 level 1)

```mermaid
flowchart TB
  ops(["Dispatcher / operations manager / analyst"])
  drv(["Driver"])
  visitor(["Anonymous demo visitor"])
  trace["TRACE<br/>resilience and decision layer"]
  idp["OIDC identity provider<br/>(provider not yet chosen)"]
  src["Customer systems<br/>CSV/XLSX, TMS/FMS exports"]
  tel["Telematics providers<br/>(designed)"]
  llm["Gemini free tier<br/>synthetic data only, optional"]
  fuel["Open fuel price data FR/ES<br/>(designed)"]
  route["Routing engine, geo tier 2/3<br/>(designed)"]
  notif["Email/SMS provider<br/>(designed)"]

  ops -->|"browser, cookie session"| trace
  visitor -->|"anonymous demo session"| trace
  drv -->|"signed acknowledgement link"| trace
  trace -->|"OIDC login"| idp
  src -->|"imports, file drops"| trace
  tel -.->|"positions, status"| trace
  trace -.->|"typed proposals only"| llm
  fuel -.->|"price observations"| trace
  route -.->|"travel matrix"| trace
  trace -.->|"notifications, links"| notif
```

## Containers (C4 level 2)

```mermaid
flowchart LR
  spa["React SPA<br/>Vite, TanStack Query"]
  subgraph image["One codebase, one Docker image"]
    api["API process<br/>FastAPI: /api v1 demo, /api/v2 tenants,<br/>SSE, BFF session"]
    wcpu["Worker --queue cpu<br/>engine, recovery, scans"]
    wio["Worker --queue io<br/>LLM, imports, providers, outbox relay"]
  end
  sqlite[("SQLite<br/>anonymous demo only")]
  pg[("PostgreSQL + RLS<br/>records, snapshots, jobs,<br/>outbox, audit")]
  prom["Prometheus + Grafana<br/>opt-in profile"]
  ext["External providers<br/>IdP, Gemini, data sources"]

  spa -->|"same-origin HTTPS"| api
  api --> sqlite
  api --> pg
  wcpu --> pg
  wio --> pg
  wio --> ext
  api --> ext
  prom -.->|"scrape /metrics if enabled"| api
```

Today only the SPA, the API process and SQLite run. The workers and PostgreSQL are the
foundation (`backend/app/jobs/`, `backend/migrations/`) and are started by the Compose
`platform` profile ([ADR 0011](../adr/0011-release-and-deployment.md)).

## Module map (inside the monolith)

```mermaid
flowchart TB
  identity --> network
  ingestion --> network
  integrations --> network
  network --> snapshots
  snapshots --> engine
  recovery --> port{{"EnginePort v1 (frozen)"}}
  port --> engine
  agents --> recovery
  jobs --> agents
  jobs --> recovery
  decisions --> jobs
  decisions --> snapshots
  decisions --> notifications
```

Rules (checked by `backend/tests/architecture/`, foundation):

- `engine` has no database, HTTP, LLM or filesystem dependency; `recovery` is pure over
  `EnginePort`.
- `agents` never write operational records; they return typed proposals.
- `ingestion` and `integrations` write operational records, never snapshots.
- Modules call each other's Python interfaces, never each other's tables.

## Implemented today vs designed

| Area | Status | Where |
|---|---|---|
| Deterministic engine v1 (graph, validator, simulator, causal evidence) | Implemented | `backend/app/engine/`, behind `backend/app/recovery/ports.py` (frozen v1) |
| Recovery orchestrator, bounded search, ranking, optional Gemini strategist | Implemented | `backend/app/recovery/`, `backend/app/agents/` |
| v1 API: health, sessions, world, graph, runs, run events (JSON and SSE), scenarios, `GET /api/benchmarks/latest` | Implemented | `backend/app/api/` |
| SQLite demo store: interrupted-run recovery, atomic admission, session TTL and rate limits, persisted daily LLM budget | Implemented | `backend/app/persistence/` |
| React UI (overview, incident, trace, Scenario Lab, graph, timeline, inspector, evidence, guided flow) | Implemented | `web/src/` |
| CI: ruff, pytest, eslint, tsc, vitest, build, contracts drift | Implemented | `.github/workflows/` |
| Pydantic v2 contracts | Foundation (in progress) | `backend/app/domain/v2/` |
| v1 ↔ v2 snapshot adapter, snapshot validation | Foundation (in progress) | `backend/app/domain/v2/adapter.py`, `validation.py` |
| PostgreSQL job store and worker runtime (heartbeat, retry classes, timeouts, graceful shutdown, tenant fairness) | Implemented, in review (PLT-03) | `backend/app/jobs/`, [job-platform.md](job-platform.md) |
| Job API: create (idempotent), get, cancel, events JSON and SSE with Last-Event-ID | Implemented, in review (PLT-03) | `backend/app/api/v2/jobs_api.py` |
| Network records and snapshot repositories, `snapshot.compile` job, snapshot endpoints | Implemented, in review (PLT-02) | `backend/app/platform/`, `backend/app/jobs/snapshot_compile.py` |
| Incidents (VEHICLE_BREAKDOWN, D-31) and recover analyses: `analysis.recover` worker handler, analyses API, atomic results | Implemented, in review (ENG-05) | `backend/app/jobs/analysis_recover.py`, `backend/app/api/v2/analyses_api.py`, [analyses.md](analyses.md) |
| Decision approval (approval only, D-37): fresh-state revalidation under a tenant lock, append-only hash-chained records, audit + outbox in one transaction, CSRF header on v2 writes | Implemented, in review (ENG-06) | `backend/app/platform/decision_store.py`, `backend/app/api/v2/decisions_api.py`, [decisions.md](decisions.md) |
| Identity port | Foundation (in progress) | `backend/app/identity/port.py` |
| Other `/api/v2` routes answering `501 NOT_IMPLEMENTED` | Foundation (in progress) | `backend/app/api/v2/` |
| Architecture boundary tests | Foundation (in progress) | `backend/tests/architecture/` |
| Opt-in `/metrics` (`TRACE_METRICS_ENABLED`, optional bearer token), per-worker metrics port, queue gauges from PostgreSQL; optional OpenTelemetry traces (off by default) | Implemented, in review (PLT-06) | [../observability/METRICS.md](../observability/METRICS.md), [ADR 0011](../adr/0011-release-and-deployment.md) |
| OIDC login, BFF session, memberships, RBAC | Designed, not implemented | [security-tenancy.md](security-tenancy.md) |
| Row-level security policies and roles | Implemented for platform tables (forced RLS, app/migrator roles, two-tenant tests) | `backend/migrations/`, `backend/tests/platform/` |
| Network CRUD API (TEN-04), CSV/XLSX import (TEN-05) | Designed, not implemented | [data-model.md](data-model.md), [snapshot-v2.md](snapshot-v2.md) |
| Engine v2 (multi-day horizon, capacity vector, driving-time state) | Designed, not implemented | [snapshot-v2.md](snapshot-v2.md) |
| N-1 vulnerability scan, robustness, Pareto, why-not | Designed, not implemented | [capability-map.md](capability-map.md) |
| Outbox relay with idempotent consumers (at least once, dedupe by event id, dead letter, retention), built-in audit fan-out | Implemented, in review (PLT-04) | `backend/app/jobs/outbox.py`, [jobs-and-events.md](jobs-and-events.md#relay-as-implemented-plt-04) |
| Notifications, audit chain verification endpoint | Designed, not implemented | [jobs-and-events.md](jobs-and-events.md) |
| Driver acknowledgement links | Designed, not implemented | [ADR 0003](../adr/0003-scope-and-positioning.md) |
| Fuel and geo provider adapters: licence registry, France pump prices, Spain disabled, Morocco FIXTURE, OSRM tier 2 adapter, provider status (in-process store, no API) | Implemented, in review (PLT-09) | `backend/app/integrations/`, [integrations.md](integrations.md) |
| Persisted observations and status, provider endpoints, geo tier 3 | Designed, not implemented | [ADR 0010](../adr/0010-fuel-and-geo-data.md), [integrations.md](integrations.md) |
| OpenTelemetry tracing | Designed, not implemented (planned ticket) | [ADR 0011](../adr/0011-release-and-deployment.md) |

## Key flows (target)

1. **Onboard:** sign in → organisation → import or enter records → validation report →
   preview graph → activate a snapshot (`snapshot:activate`).
2. **Prevent:** scheduled N-1 scan on the active snapshot → ranked single points of
   failure.
3. **Recover:** report incident → job pins the active snapshot → deterministic search
   (plus optional AI candidates on synthetic data) → engine evaluation → ranked plans with
   evidence → approval with stale-snapshot check (`409` if stale) → notifications and
   acknowledgement links.
4. **Adapt:** a new event invalidates an approved plan (`plan.invalidated`) → re-plan from
   the approved plan.

## Ticket families

Work is tracked in `docs/implementation/tasks.json`. Families: `ENG-*` and `PLT-*`
(Wassim: engine, platform), `AI-*` (Soultane: AI and decision intelligence), `TEN-*`
(Aya 1: tenant operations, identity UI, CRUD, imports, approval UI, shell), `RES-*`
(Aya 2: resilience, verification, N-1, graphs, oracles, e2e, observability dashboards),
`INT-*` (shared integration slice). Ownership is module responsibility, not hierarchy.
