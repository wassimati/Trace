# Aya 1 — tasks (generated from docs/implementation/tasks.json)

Order: by phase (submission first), then priority. A task can start when every
dependency is `done` or its contract is frozen (PLT-01).

## INT-02 — Demo video, README pitch and judging walkthrough (all four contribute)

- Phase / priority / status: submission / P0 / todo
- Reviewer: Aya 2
- Depends on: PLT-07 (Wassim, done)
- Paths: README.md, docs/
- Spec: docs/enterprise-review/16-assessment-and-recommendations.md
- Acceptance:
  - [ ] claims table respected (no 'optimal', no 'AI finds better')
  - [ ] video uses the deployed demo

## TEN-09 — Honest AI page: benchmark results from /api/benchmarks/latest and what AI did in this run

- Phase / priority / status: submission / P1 / in_review
- Reviewer: Aya 2
- Depends on: P0-06 (Wassim, done)
- Paths: web/src/features/
- Spec: docs/implementation/AI_PLAN.md
- Acceptance:
  - [ ] numbers come only from the API (origin ENGINE)
  - [ ] no claim that AI beats search

## TEN-01 — App shell v2: org scope, auth routes, feature flags; real API mode never falls back to mocks

- Phase / priority / status: v2 / P1 / in_review
- Reviewer: Aya 2
- Depends on: PLT-01 (Wassim, in_review)
- Paths: web/src/app/, web/src/api/
- Spec: docs/architecture/capability-map.md
- Acceptance:
  - [ ] test proves no silent mock fallback
  - [ ] v1 demo unaffected

## TEN-02 — Identity: OIDC adapter behind IdentityPort, BFF secure session, permission dependency

- Phase / priority / status: v2 / P1 / in_review
- Reviewer: Wassim
- Depends on: PLT-02 (Wassim, in_review)
- Paths: backend/app/identity/
- Spec: docs/adr/0006-identity-tenancy-rls.md
- Acceptance:
  - [ ] no production bypass
  - [ ] escalation and IDOR tests
  - [ ] provider chosen after EU residency check

## TEN-03 — Organizations and memberships API + UI

- Phase / priority / status: v2 / P1 / in_review
- Reviewer: Aya 2
- Depends on: TEN-02 (Aya 1, in_review)
- Paths: backend/app/api/v2/, web/src/features/
- Spec: docs/architecture/security-tenancy.md
- Acceptance:
  - [ ] cannot grant permissions the caller lacks

## TEN-04 — Network CRUD API + UI (If-Match versions)

- Phase / priority / status: v2 / P1 / in_review
- Reviewer: Aya 2
- Depends on: TEN-02 (Aya 1, in_review), PLT-02 (Wassim, in_review)
- Paths: backend/app/network/ (new), web/src/features/
- Spec: docs/architecture/data-model.md
- Acceptance:
  - [ ] 409/412 on concurrent edits
  - [ ] site scope enforced

## TEN-05 — Import: CSV/JSON upload -> validation job -> preview

- Phase / priority / status: v2 / P1 / in_review
- Reviewer: Aya 2
- Depends on: PLT-03 (Wassim, in_review), TEN-04 (Aya 1, in_review)
- Paths: backend/app/imports/ (new), web/src/features/
- Spec: docs/implementation/FEATURE_SPECS.md
- Acceptance:
  - [ ] uses validate_snapshot codes
  - [ ] invalid fixture shows all 7 issues

## TEN-06 — Snapshot activation API + UI

- Phase / priority / status: v2 / P1 / in_review
- Reviewer: Aya 2
- Depends on: TEN-05 (Aya 1, in_review), PLT-02 (Wassim, in_review)
- Paths: backend/app/api/v2/, web/src/features/
- Spec: docs/architecture/snapshot-v2.md
- Acceptance:
  - [ ] only valid snapshots activate
  - [ ] emits snapshot.created

## TEN-07 — Approval UI with stale-snapshot (409) handling

- Phase / priority / status: v2 / P1 / in_review
- Reviewer: Aya 2
- Depends on: ENG-06 (Wassim, in_review)
- Paths: web/src/features/decision/
- Spec: docs/implementation/FEATURE_SPECS.md
- Acceptance:
  - [ ] stale plan forces re-evaluation

## TEN-08 — Driver acknowledgement links and notification records

- Phase / priority / status: v2 / P2 / in_review
- Reviewer: Aya 2
- Depends on: ENG-06 (Wassim, in_review)
- Paths: backend/app/notifications/ (new), web/src/features/
- Spec: docs/implementation/FEATURE_SPECS.md
- Acceptance:
  - [ ] signed, expiring, single-decision tokens

## Reviews assigned to you

| ID | Task | Owner | Reviewer | Priority | Status | Depends on |
|---|---|---|---|---|---|---|
| AI-06 | Benchmark forensics: store proposed plans and prompts; explain the EUR 3,075 plateau | Soultane | Aya 1 | P0 | in_review | — |
| AI-07 | Search-guided Gemini revision with baseline retention | Soultane | Aya 1 | P1 | in_review | AI-06 |
| AI-08 | Benchmark matrix at matched evaluation budgets + promotion gate report | Soultane | Aya 1 | P1 | in_progress | AI-07 |
| AI-09 | Pareto set, lexicographic tie-break, SearchCoverage, exhaustive certificate on small worlds | Soultane | Aya 1 | P1 | in_review | PLT-01 |
| AI-10 | Why-not (ContrastiveExplanation) + ActionAttribution + grounding check | Soultane | Aya 1 | P1 | in_review | AI-09 |
| AI-12 | Intake v2: IncidentDraft / ClarificationRequest for every kind | Soultane | Aya 1 | P2 | in_review | ENG-04 |
| AI-14 | Operator copilot: questions -> grounded answers or typed what-ifs | Soultane | Aya 1 | P2 | in_review | AI-10 |
