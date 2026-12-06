# Wassim — tasks (generated from docs/implementation/tasks.json)

Order: by phase (submission first), then priority. A task can start when every
dependency is `done` or its contract is frozen (PLT-01).

## PLT-07 — Deploy the v0.2-stable demo on an approved free host, warm-up and smoke

- Phase / priority / status: submission / P0 / todo
- Reviewer: Soultane
- Depends on: P0-07 (Wassim, done)
- Paths: Dockerfile, docs/implementation/GATES.md
- Spec: docs/adr/0011-release-and-deployment.md
- Acceptance:
  - [ ] public URL answers scripts/smoke.py --spa
  - [ ] cold-start warm-up documented
  - [ ] no paid service, no real data

## PLT-01 — Contract freeze sign-off: v2 contracts, endpoint catalog, change process (all four review)

- Phase / priority / status: foundation / P0 / in_review
- Reviewer: Soultane
- Depends on: none
- Paths: backend/app/domain/v2/, backend/app/api/v2/, docs/contracts/
- Spec: docs/contracts/CHANGE_PROCESS.md
- Acceptance:
  - [ ] each member approves the PR touching their endpoints
  - [ ] freeze SHA recorded in docs/contracts/FREEZE.md

## ENG-01 — Engine evaluates WorldSnapshotV2 natively (multi-day, minor units) keeping v1 goldens

- Phase / priority / status: v2 / P1 / in_review
- Reviewer: Soultane
- Depends on: PLT-01 (Wassim, in_review)
- Paths: backend/app/engine/
- Spec: docs/architecture/snapshot-v2.md
- Acceptance:
  - [ ] v1 goldens and golden v2 unchanged
  - [ ] no float money in v2 path

## ENG-04 — Incident kinds v2 (driver unavailable, leg delay, site disruption) in the engine + incidents API for them (VEHICLE_BREAKDOWN storage/API delivered by ENG-05, D-31)

- Phase / priority / status: v2 / P1 / todo
- Reviewer: Soultane
- Depends on: ENG-01 (Wassim, in_review)
- Paths: backend/app/engine/, backend/app/api/v2/
- Spec: docs/implementation/FEATURE_SPECS.md
- Acceptance:
  - [ ] hand-calculated case per kind

## ENG-05 — analysis.recover job handler on the worker + analyses API

- Phase / priority / status: v2 / P1 / in_review
- Reviewer: Soultane
- Depends on: PLT-03 (Wassim, in_review), ENG-01 (Wassim, in_review)
- Paths: backend/app/jobs/, backend/app/api/v2/, backend/app/platform/, backend/migrations/
- Spec: docs/implementation/FEATURE_SPECS.md
- Acceptance:
  - [ ] results carry provenance (snapshot hash, engine version)
  - [ ] incidents (VEHICLE_BREAKDOWN slice of ENG-04, D-31) and analyses API on PostgreSQL with RLS
  - [ ] analysis + job created atomically; results written in the fenced success transaction

## ENG-06 — Atomic decision approval: fresh-state validation, 409 STALE_SNAPSHOT, hash-chained records

- Phase / priority / status: v2 / P1 / in_review
- Reviewer: Soultane
- Depends on: PLT-02 (Wassim, in_review), ENG-05 (Wassim, in_review)
- Paths: backend/app/api/v2/, backend/migrations/
- Spec: docs/architecture/jobs-and-events.md
- Acceptance:
  - [ ] race test: two approvals, one wins
  - [ ] approval limit enforced

## PLT-02 — PostgreSQL repositories (network, snapshots) with tenant_tx; snapshot compile job

- Phase / priority / status: v2 / P1 / in_review
- Reviewer: Soultane
- Depends on: PLT-01 (Wassim, in_review)
- Paths: backend/app/platform/, backend/migrations/
- Spec: docs/architecture/data-model.md
- Acceptance:
  - [ ] every query runs in tenant_tx
  - [ ] two-tenant negative tests
  - [ ] snapshot compile reuses validate_snapshot

## PLT-03 — Job API: POST/GET/cancel + resumable SSE on JobStore

- Phase / priority / status: v2 / P1 / in_review
- Reviewer: Soultane
- Depends on: PLT-01 (Wassim, in_review)
- Paths: backend/app/api/v2/, backend/app/jobs/
- Spec: docs/architecture/jobs-and-events.md
- Acceptance:
  - [ ] 202/200 idempotent replay
  - [ ] SSE resumes from Last-Event-ID
  - [ ] tenant B gets 404

## ENG-02 — Cache keys and deterministic replay store (LLM outputs stored)

- Phase / priority / status: v2 / P2 / todo
- Reviewer: Soultane
- Depends on: ENG-01 (Wassim, in_review), PLT-02 (Wassim, in_review)
- Paths: backend/app/engine/, backend/app/platform/
- Spec: docs/architecture/snapshot-v2.md
- Acceptance:
  - [ ] replay without calling the model gives identical results

## ENG-03 — Measure engine scale at 250 and 2,500 vehicles

- Phase / priority / status: v2 / P2 / todo
- Reviewer: Soultane
- Depends on: ENG-01 (Wassim, in_review)
- Paths: bench/, backend/app/data/snapshot_generator.py
- Spec: docs/implementation/GATES.md
- Acceptance:
  - [ ] measured p95 published with hardware; no extrapolated claims

## ENG-07 — FX-06: positioning-deadline cost (explicit obligation on empty last legs)

- Phase / priority / status: v2 / P2 / in_review
- Reviewer: Soultane
- Depends on: ENG-01 (Wassim, in_review)
- Paths: backend/app/engine/
- Spec: docs/architecture/positioning-cost.md
- Acceptance:
  - [ ] independent hand-calculated golden case by Aya 2 (pending)
  - [ ] contract proposal approved (pending)
  - [ ] v1 and existing snapshot results unchanged

## PLT-04 — Outbox relay with idempotent consumers

- Phase / priority / status: v2 / P2 / todo
- Reviewer: Soultane
- Depends on: PLT-03 (Wassim, in_review)
- Paths: backend/app/jobs/
- Spec: docs/architecture/jobs-and-events.md
- Acceptance:
  - [ ] at-least-once delivery, consumers dedupe by event id

## PLT-06 — Metrics coverage + OpenTelemetry traces (optional profile)

- Phase / priority / status: v2 / P2 / todo
- Reviewer: Soultane
- Depends on: PLT-03 (Wassim, in_review)
- Paths: backend/app/platform/, ops/observability/
- Spec: docs/adr/0011-release-and-deployment.md
- Acceptance:
  - [ ] job and run metrics
  - [ ] traces off by default

## PLT-08 — Backup/restore drill and rollback runbook

- Phase / priority / status: v2 / P2 / todo
- Reviewer: Soultane
- Depends on: PLT-02 (Wassim, in_review)
- Paths: docs/implementation/GATES.md
- Spec: docs/implementation/GATES.md
- Acceptance:
  - [ ] restore drill executed and timed

## PLT-09 — Fuel and geo provider adapters (tier 1-2) with ProviderStatus

- Phase / priority / status: v2 / P2 / todo
- Reviewer: Soultane
- Depends on: PLT-02 (Wassim, in_review)
- Paths: backend/app/integrations/ (new)
- Spec: docs/adr/0010-fuel-and-geo-data.md
- Acceptance:
  - [ ] licence checked per source
  - [ ] Morocco: no official data, FIXTURE only

## INT-01 — Integration slice (all four): import -> activate -> incident -> analysis -> why-not -> approve (stale check) -> audit; tenant B negative tests

- Phase / priority / status: integration / P1 / todo
- Reviewer: Aya 2
- Depends on: TEN-06 (Aya 1, todo), ENG-05 (Wassim, in_review), AI-10 (Soultane, in_review), RES-06 (Aya 2, in_progress), ENG-06 (Wassim, in_review)
- Paths: backend/tests/integration/ (new), web/e2e/
- Spec: docs/implementation/ROADMAP.md
- Acceptance:
  - [ ] one scripted run, two tenants, all checks green in CI

## Reviews assigned to you

| ID | Task | Owner | Reviewer | Priority | Status | Depends on |
|---|---|---|---|---|---|---|
| RES-08 | Real-API end-to-end test (Playwright against the built image) in CI | Aya 2 | Wassim | P0 | todo | P0-07 |
| RES-02 | N-1 vulnerability scan on the demo world (engine v1 via adapter) -> VulnerabilityReport | Aya 2 | Wassim | P1 | todo | PLT-01 |
| RES-01 | Independent re-check of golden v2 (transfer/hold) and sign-off of the v1 oracle | Aya 2 | Wassim | P0 | todo | — |
| AI-11 | My Plan backend (needs PlanSource OPERATOR contract change) | Soultane | Wassim | P1 | todo | PLT-01 |
| AI-13 | Durable LLM reservations and global quota in PostgreSQL | Soultane | Wassim | P2 | todo | PLT-02 |
| TEN-02 | Identity: OIDC adapter behind IdentityPort, BFF secure session, permission dependency | Aya 1 | Wassim | P1 | todo | PLT-02 |
| RES-03 | Safety envelope (absorbable delay per connection) | Aya 2 | Wassim | P2 | todo | ENG-01 |
| RES-05 | Vulnerability and robustness views on the graph | Aya 2 | Wassim | P2 | todo | RES-02, RES-04 |
| RES-06 | Two-tenant negative tests (API + UI): IDOR, SSE, imports, jobs | Aya 2 | Wassim | P1 | in_progress | TEN-03, PLT-03 |
| RES-07 | Grafana dashboards and alerts on TRACE metrics | Aya 2 | Wassim | P2 | todo | PLT-06 |
