# Aya 2 — tasks (generated from docs/implementation/tasks.json)

Order: by phase (submission first), then priority. A task can start when every
dependency is `done` or its contract is frozen (PLT-01).

## RES-08 — Real-API end-to-end test (Playwright against the built image) in CI

- Phase / priority / status: submission / P0 / in_review
- Reviewer: Wassim
- Depends on: P0-07 (Wassim, done)
- Paths: web/e2e/, .github/workflows/
- Spec: docs/implementation/GATES.md
- Acceptance:
  - [ ] runs against the Docker image, not mocks
  - [ ] fails if any request falls back to fixtures

## RES-02 — N-1 vulnerability scan on the demo world (engine v1 via adapter) -> VulnerabilityReport

- Phase / priority / status: submission / P1 / in_review
- Reviewer: Wassim
- Depends on: PLT-01 (Wassim, in_review)
- Paths: backend/app/resilience/ (new), backend/tests/resilience/ (new)
- Spec: docs/implementation/FEATURE_SPECS.md
- Acceptance:
  - [ ] each vehicle/driver failure recovered with bounded search
  - [ ] ranked by cost after recovery
  - [ ] hand-checked for 2 failures

## RES-01 — Independent re-check of golden v2 (transfer/hold) and sign-off of the v1 oracle

- Phase / priority / status: foundation / P0 / in_review
- Reviewer: Wassim
- Depends on: none
- Paths: backend/tests/contracts/golden_v2/, docs/golden/
- Spec: backend/tests/contracts/golden_v2/README.md
- Acceptance:
  - [ ] recomputed by hand by someone other than the author
  - [ ] sign-off recorded

## RES-04 — Robust grid over uncertain repair durations (minimax regret)

- Phase / priority / status: v2 / P1 / in_review
- Reviewer: Soultane
- Depends on: ENG-05 (Wassim, in_review)
- Paths: backend/app/resilience/ (new)
- Spec: docs/implementation/FEATURE_SPECS.md
- Acceptance:
  - [ ] grid values and regret reproducible

## RES-06 — Two-tenant negative tests (API + UI): IDOR, SSE, imports, jobs

- Phase / priority / status: v2 / P1 / in_review
- Reviewer: Wassim
- Depends on: TEN-03 (Aya 1, in_review), PLT-03 (Wassim, in_review)
- Paths: backend/tests/, web/e2e/
- Spec: docs/architecture/security-tenancy.md
- Acceptance:
  - [ ] tenant B never sees tenant A data through any route

## RES-03 — Safety envelope (absorbable delay per connection)

- Phase / priority / status: v2 / P2 / in_review
- Reviewer: Wassim
- Depends on: ENG-01 (Wassim, in_review)
- Paths: backend/app/resilience/ (new)
- Spec: docs/implementation/FEATURE_SPECS.md
- Acceptance:
  - [ ] hand-checked on the demo world

## RES-05 — Vulnerability and robustness views on the graph

- Phase / priority / status: v2 / P2 / in_review
- Reviewer: Wassim
- Depends on: RES-02 (Aya 2, in_review), RES-04 (Aya 2, in_review)
- Paths: web/src/features/graph/, web/src/features/evidence/
- Spec: docs/implementation/FEATURE_SPECS.md
- Acceptance:
  - [ ] numbers only from ENGINE results

## RES-07 — Grafana dashboards and alerts on TRACE metrics

- Phase / priority / status: v2 / P2 / in_review
- Reviewer: Wassim
- Depends on: PLT-06 (Wassim, in_review)
- Paths: ops/observability/
- Spec: docs/adr/0011-release-and-deployment.md
- Acceptance:
  - [ ] dashboards provisioned from files

## Reviews assigned to you

| ID | Task | Owner | Reviewer | Priority | Status | Depends on |
|---|---|---|---|---|---|---|
| TEN-09 | Honest AI page: benchmark results from /api/benchmarks/latest and what AI did in this run | Aya 1 | Aya 2 | P1 | in_review | P0-06 |
| INT-02 | Demo video, README pitch and judging walkthrough (all four contribute) | Aya 1 | Aya 2 | P0 | todo | PLT-07 |
| TEN-01 | App shell v2: org scope, auth routes, feature flags; real API mode never falls back to mocks | Aya 1 | Aya 2 | P1 | in_review | PLT-01 |
| TEN-03 | Organizations and memberships API + UI | Aya 1 | Aya 2 | P1 | in_review | TEN-02 |
| TEN-04 | Network CRUD API + UI (If-Match versions) | Aya 1 | Aya 2 | P1 | in_review | TEN-02, PLT-02 |
| TEN-05 | Import: CSV/JSON upload -> validation job -> preview | Aya 1 | Aya 2 | P1 | in_review | PLT-03, TEN-04 |
| TEN-06 | Snapshot activation API + UI | Aya 1 | Aya 2 | P1 | in_review | TEN-05, PLT-02 |
| TEN-07 | Approval UI with stale-snapshot (409) handling | Aya 1 | Aya 2 | P1 | in_review | ENG-06 |
| TEN-08 | Driver acknowledgement links and notification records | Aya 1 | Aya 2 | P2 | in_review | ENG-06 |
| INT-01 | Integration slice (all four): import -> activate -> incident -> analysis -> why-not -> approve (stale check) -> audit; tenant B negative tests | Wassim | Aya 2 | P1 | in_progress | TEN-06, ENG-05, AI-10, RES-06, ENG-06 |
