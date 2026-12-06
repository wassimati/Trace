# Soultane — tasks (generated from docs/implementation/tasks.json)

Order: by phase (submission first), then priority. A task can start when every
dependency is `done` or its contract is frozen (PLT-01).

## AI-06 — Benchmark forensics: store proposed plans and prompts; explain the EUR 3,075 plateau

- Phase / priority / status: submission / P0 / in_review
- Reviewer: Aya 1
- Depends on: none
- Paths: bench/, backend/app/agents/
- Spec: docs/implementation/AI_PLAN.md
- Acceptance:
  - [ ] plans stored per case
  - [ ] hypotheses in AI_PLAN.md confirmed or rejected with evidence
  - [ ] intake score labelled as the rule-based parser

## AI-07 — Search-guided Gemini revision with baseline retention

- Phase / priority / status: v2 / P1 / in_review
- Reviewer: Aya 1
- Depends on: AI-06 (Soultane, in_review)
- Paths: backend/app/agents/, backend/app/recovery/
- Spec: docs/implementation/AI_PLAN.md
- Acceptance:
  - [ ] best deterministic plan always kept
  - [ ] <=3 typed plans not in top-k
  - [ ] no model code executed

## AI-08 — Benchmark matrix at matched evaluation budgets + promotion gate report

- Phase / priority / status: v2 / P1 / in_progress
- Reviewer: Aya 1
- Depends on: AI-07 (Soultane, in_review)
- Paths: bench/
- Spec: docs/implementation/AI_PLAN.md
- Acceptance:
  - [ ] held-out cases, repeats, regret vs best known
  - [ ] gate decision recorded honestly

## AI-09 — Pareto set, lexicographic tie-break, SearchCoverage, exhaustive certificate on small worlds

- Phase / priority / status: v2 / P1 / in_review
- Reviewer: Aya 1
- Depends on: PLT-01 (Wassim, in_review)
- Paths: backend/app/recovery/
- Spec: docs/implementation/FEATURE_SPECS.md
- Acceptance:
  - [ ] certificate only when every plan was evaluated
  - [ ] hold-10 vs hold-15 tie resolved visibly

## AI-10 — Why-not (ContrastiveExplanation) + ActionAttribution + grounding check

- Phase / priority / status: v2 / P1 / in_review
- Reviewer: Aya 1
- Depends on: AI-09 (Soultane, in_review)
- Paths: backend/app/recovery/, backend/app/agents/
- Spec: docs/implementation/FEATURE_SPECS.md
- Acceptance:
  - [ ] every statement cites evidence ids
  - [ ] grounded=false when a check fails

## AI-11 — My Plan backend (needs PlanSource OPERATOR contract change)

- Phase / priority / status: v2 / P1 / in_review
- Reviewer: Wassim
- Depends on: PLT-01 (Wassim, in_review)
- Paths: backend/app/recovery/, backend/app/domain/actions.py (contract change)
- Spec: docs/implementation/FEATURE_SPECS.md
- Acceptance:
  - [ ] operator plan evaluated by the engine and compared with the recommendation

## AI-12 — Intake v2: IncidentDraft / ClarificationRequest for every kind

- Phase / priority / status: v2 / P2 / in_review
- Reviewer: Aya 1
- Depends on: ENG-04 (Wassim, todo)
- Paths: backend/app/agents/
- Spec: docs/implementation/AI_PLAN.md
- Acceptance:
  - [ ] free text never invents entity ids
  - [ ] clarification when ambiguous

## AI-13 — Durable LLM reservations and global quota in PostgreSQL

- Phase / priority / status: v2 / P2 / in_progress
- Reviewer: Wassim
- Depends on: PLT-02 (Wassim, in_review)
- Paths: backend/app/agents/budget.py, backend/migrations/
- Spec: docs/architecture/jobs-and-events.md
- Acceptance:
  - [ ] reservation before call; crash counts as used

## AI-14 — Operator copilot: questions -> grounded answers or typed what-ifs

- Phase / priority / status: v2 / P2 / in_review
- Reviewer: Aya 1
- Depends on: AI-10 (Soultane, in_review)
- Paths: backend/app/agents/
- Spec: docs/implementation/AI_PLAN.md
- Acceptance:
  - [ ] what-ifs are typed and evaluated by the engine, never applied automatically

## Reviews assigned to you

| ID | Task | Owner | Reviewer | Priority | Status | Depends on |
|---|---|---|---|---|---|---|
| PLT-07 | Deploy the v0.2-stable demo on an approved free host, warm-up and smoke | Wassim | Soultane | P0 | todo | P0-07 |
| PLT-01 | Contract freeze sign-off: v2 contracts, endpoint catalog, change process (all four review) | Wassim | Soultane | P0 | in_review | — |
| PLT-02 | PostgreSQL repositories (network, snapshots) with tenant_tx; snapshot compile job | Wassim | Soultane | P1 | in_review | PLT-01 |
| PLT-03 | Job API: POST/GET/cancel + resumable SSE on JobStore | Wassim | Soultane | P1 | in_review | PLT-01 |
| PLT-04 | Outbox relay with idempotent consumers | Wassim | Soultane | P2 | todo | PLT-03 |
| PLT-06 | Metrics coverage + OpenTelemetry traces (optional profile) | Wassim | Soultane | P2 | todo | PLT-03 |
| PLT-08 | Backup/restore drill and rollback runbook | Wassim | Soultane | P2 | todo | PLT-02 |
| PLT-09 | Fuel and geo provider adapters (tier 1-2) with ProviderStatus | Wassim | Soultane | P2 | todo | PLT-02 |
| ENG-01 | Engine evaluates WorldSnapshotV2 natively (multi-day, minor units) keeping v1 goldens | Wassim | Soultane | P1 | in_review | PLT-01 |
| ENG-02 | Cache keys and deterministic replay store (LLM outputs stored) | Wassim | Soultane | P2 | todo | ENG-01, PLT-02 |
| ENG-03 | Measure engine scale at 250 and 2,500 vehicles | Wassim | Soultane | P2 | todo | ENG-01 |
| ENG-04 | Incident kinds v2 (driver unavailable, leg delay, site disruption) in the engine + incidents API for them (VEHICLE_BREAKDOWN storage/API delivered by ENG-05, D-31) | Wassim | Soultane | P1 | todo | ENG-01 |
| ENG-05 | analysis.recover job handler on the worker + analyses API | Wassim | Soultane | P1 | in_review | PLT-03, ENG-01 |
| ENG-06 | Atomic decision approval: fresh-state validation, 409 STALE_SNAPSHOT, hash-chained records | Wassim | Soultane | P1 | in_review | PLT-02, ENG-05 |
| ENG-07 | FX-06: end-of-horizon and repositioning cost term | Wassim | Soultane | P2 | todo | ENG-01 |
| RES-04 | Robust grid over uncertain repair durations (minimax regret) | Aya 2 | Soultane | P1 | todo | ENG-05 |
