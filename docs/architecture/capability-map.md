# Capability map

Each capability has one backend package, its frontend feature directories, an owner and a
status. Ownership is module responsibility, not hierarchy; every change to a shared
contract follows the procedure in `CLAUDE.md`. Ticket details live in
`docs/implementation/tasks.json`.

Status labels: **Implemented**, **Foundation (in progress)** (being built on the foundation
branch at the cited path), **Designed, not implemented**. A path marked *(proposed)* does
not exist yet; its final name is fixed by the ticket that creates it.

## Summary

| Capability | Backend package | Frontend feature dir | Owner (tickets) | Status |
|---|---|---|---|---|
| Identity and tenancy | `backend/app/identity/` | `web/src/features/auth/`, `web/src/features/org/` *(proposed)* | Wassim (PLT-\*) backend; Aya 1 (TEN-\*) UI | Port: foundation. Rest: designed, not implemented |
| Network (operational records) | `backend/app/network/` *(proposed)* | `web/src/features/network/` *(proposed)* | Aya 1 (TEN-\*); persistence and RLS with Wassim (PLT-\*) | Designed, not implemented |
| Ingestion (CSV/XLSX import) | `backend/app/ingestion/` *(proposed)* | `web/src/features/imports/` *(proposed)* | Aya 1 (TEN-\*); validation rules verified by Aya 2 (RES-\*) | Designed, not implemented |
| Snapshots | `backend/app/domain/v2/` (contracts, adapter, validation); `backend/app/snapshots/` *(proposed, compiler and store)* | — (consumed by all) | Wassim (ENG-\*) | Contracts, adapter, validation: foundation. Compiler, store: designed, not implemented |
| Engine | `backend/app/engine/` behind `backend/app/recovery/ports.py` | `web/src/features/graph/`, `timeline/`, `inspector/`, `evidence/` (consumers) | Wassim (ENG-\*) | v1 implemented; v2 extensions designed, not implemented |
| Recovery (search, ranking, explanations) | `backend/app/recovery/` | `web/src/features/scenarios/`, `decision/`, `trace/` | Soultane (AI-\*) | Bounded search and ranking implemented; Pareto, why-not, attribution designed, not implemented |
| Resilience (N-1, robustness) | `backend/app/recovery/` *(new modules proposed)* | `web/src/features/resilience/` *(proposed)*, `graph/` overlays | Aya 2 (RES-\*), engine interface with Wassim | Designed, not implemented |
| Agents (AI) | `backend/app/agents/` | `web/src/features/incident/`, `trace/` | Soultane (AI-\*) | Intake, orchestrator, explainer, optional Gemini strategist implemented |
| Runs and jobs | v1: `backend/app/api/service.py`, `backend/app/persistence/`; v2: `backend/app/jobs/` | `web/src/features/trace/` | Wassim (PLT-\*) | v1 runs implemented (demo); v2 job store and worker: foundation |
| Decisions (approval, ledger, outcome, audit) | `backend/app/decisions/` *(proposed)* | `web/src/features/decision/` (exists), `web/src/features/approvals/` *(proposed)* | Wassim (PLT-\*) backend; Aya 1 (TEN-\*) approval UI | Designed, not implemented |
| Notifications and acknowledgement links | `backend/app/notifications/` *(proposed)* | driver acknowledgement page *(proposed)* | INT-\* (shared slice) | Designed, not implemented |
| Integrations, geo, fuel | `backend/app/integrations/` (flat modules: `fuel_fr`, `fuel_es`, `fuel_ma`, `geo_osrm`, `runner`) | `web/src/features/settings/` provider status *(proposed)* | Wassim (PLT-09) adapters; INT-\* (shared slice) | Adapters, licence registry and status implemented, in review (PLT-09); persistence and API designed, not implemented ([integrations.md](integrations.md)) |
| Observability | `backend/app/platform/{metrics,metrics_server,tracing}.py`, `backend/app/jobs/metrics.py`; `/metrics` opt-in | Grafana dashboards (Compose `observability` profile) | Wassim (PLT-\*) metrics; Aya 2 (RES-\*) dashboards | `/metrics` + per-worker metrics + optional OpenTelemetry traces (off by default): implemented, in review (PLT-06, [METRICS.md](../observability/METRICS.md)). Dashboards: RES-07 |

The anonymous demo shell (`web/src/app/`, `web/src/ui/`, `web/src/api/`,
`web/src/features/{overview,guided}/`) stays owned by Aya 1 and keeps working throughout.

## Capability notes

### Identity and tenancy
OIDC through `IdentityPort` (`backend/app/identity/port.py`), BFF cookie session,
organisations, memberships, roles, permission strings, site scope, approval limit, break-glass
access. A development identity exists only when `TRACE_ENV` is `dev` or `test`.
See [security-tenancy.md](security-tenancy.md) and [ADR 0006](../adr/0006-identity-tenancy-rls.md).

### Network
Minimal native records: sites, locations, lanes, vehicles, drivers, equipment, customers and
service contracts, trips, legs, shipments, availability. Not a TMS: no orders, invoices or
documents. Entities in [data-model.md](data-model.md).

### Ingestion
Templates per entity, upload, column mapping, row-level validation in plain language,
preview, idempotent commit per file hash, daily re-import with a diff. Imports run as `io`
jobs. Adapters write operational records only.

### Snapshots
Pure compiler from operational records at a watermark to an immutable `WorldSnapshotV2`;
activation pointer per tenant; v1 adapter for the demo and the golden oracle.
See [snapshot-v2.md](snapshot-v2.md).

### Engine
Deterministic scheduler, dependency graph, validator, simulator and causal evidence behind
the frozen `EnginePort` v1. v2 extensions are additive and each needs independent oracle
cases written by someone other than the implementer.

### Recovery and resilience
Candidate generation (greedy, bounded search, operator plan, optional AI candidates),
engine evaluation, ranking with the deterministic baseline always retained
([ADR 0009](../adr/0009-ai-baseline-retention.md)). Resilience adds N-1 scans and robustness
grids as functions over `EnginePort`, run as `cpu` jobs.

### Agents
Intake (free text to typed incident or clarification), optional strategist, explainer.
Gemini free tier on synthetic data only; fake LLM in tests; deterministic mode is complete.

### Runs and jobs
v1: demo runs in the API process with SQLite. v2: durable jobs on PostgreSQL leases, `cpu`
and `io` queues, resumable SSE. See [jobs-and-events.md](jobs-and-events.md).

### Decisions
Approval with atomic permission, site, limit and stale-snapshot checks (`409` when stale),
decision record, override reason, execution status, outcome, append-only audit.

### Notifications
Outbox-driven delivery with recorded attempts; driver acknowledgement links (signed,
expiring, single purpose). No native driver app.

### Integrations, geo, fuel
Provider ports with provenance and status: telematics (per design partner), routing (geo
tiers 1–3), fuel prices (France and Spain open data; Morocco has none). Fuel is a cost input
only. See [ADR 0010](../adr/0010-fuel-and-geo-data.md).

### Observability
Structured logs with request, tenant, job and correlation ids; no free text or secrets at
info level. Opt-in Prometheus `/metrics`; Grafana dashboards in the opt-in Compose profile.
OpenTelemetry is a planned ticket.

## Dependencies between capabilities

```mermaid
flowchart LR
  ID["Identity and tenancy"] --> NET["Network"]
  ID --> JOBS["Runs and jobs"]
  ING["Ingestion"] --> NET
  INTG["Integrations, geo, fuel"] --> NET
  NET --> SNAP["Snapshots"]
  SNAP --> ENG["Engine"]
  ENG --> REC["Recovery and resilience"]
  REC --> AG["Agents"]
  JOBS --> REC
  JOBS --> AG
  REC --> DEC["Decisions"]
  DEC --> NOTIF["Notifications"]
  OBS["Observability"] -.-> JOBS
  OBS -.-> DEC
```

Critical path: snapshot v2 contracts → engine v2 → recovery and resilience → result
schemas. Frontend work proceeds on labelled `FIXTURE` data until endpoints leave `501`.
