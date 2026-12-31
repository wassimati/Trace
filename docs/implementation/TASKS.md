# Task inventory (generated — edit docs/implementation/tasks.json, then run scripts/tasks.py)

Every task has one owner and a named reviewer (rotation Wassim → Soultane → Aya 1 → Aya 2 →
Wassim, or the owner of the module the task depends on). Owning a task is module
responsibility, not authority over anyone. The graph below is checked to be acyclic in CI.

## phase0

| ID | Task | Owner | Reviewer | Priority | Status | Depends on |
|---|---|---|---|---|---|---|
| P0-01 | Interrupted runs fail at startup; >8 stale runs never block the service | Wassim | Soultane | P0 | done | — |
| P0-02 | Atomic run admission with indexed status column + race test | Wassim | Soultane | P0 | done | P0-01 |
| P0-03 | Session rate limit, capacity cap and idle-session GC | Wassim | Soultane | P0 | done | — |
| P0-04 | Durable daily LLM budget (SQLite, atomic reservation) | Wassim | Soultane | P0 | done | — |
| P0-05 | CI: pin setup-uv; strict Linux repro | Wassim | Soultane | P0 | done | — |
| P0-06 | GET /api/benchmarks/latest + benchmark metadata + Docker inclusion | Wassim | Soultane | P0 | done | — |
| P0-07 | Reconcile stale docs; FX-06 tracked as ENG-07; real smoke test | Wassim | Soultane | P0 | done | — |

## submission

| ID | Task | Owner | Reviewer | Priority | Status | Depends on |
|---|---|---|---|---|---|---|
| PLT-07 | Deploy the v0.2-stable demo on an approved free host, warm-up and smoke | Wassim | Soultane | P0 | done | P0-07 |
| RES-08 | Real-API end-to-end test (Playwright against the built image) in CI | Aya 2 | Wassim | P0 | in_review | P0-07 |
| AI-06 | Benchmark forensics: store proposed plans and prompts; explain the EUR 3,075 plateau | Soultane | Aya 1 | P0 | in_review | — |
| TEN-09 | Honest AI page: benchmark results from /api/benchmarks/latest and what AI did in this run | Aya 1 | Aya 2 | P1 | in_review | P0-06 |
| RES-02 | N-1 vulnerability scan on the demo world (engine v1 via adapter) -> VulnerabilityReport | Aya 2 | Wassim | P1 | in_review | PLT-01 |
| INT-02 | Demo video, README pitch and judging walkthrough (all four contribute) | Aya 1 | Aya 2 | P0 | todo | PLT-07 |

## foundation

| ID | Task | Owner | Reviewer | Priority | Status | Depends on |
|---|---|---|---|---|---|---|
| PLT-01 | Contract freeze sign-off: v2 contracts, endpoint catalog, change process (all four review) | Wassim | Soultane | P0 | in_review | — |
| RES-01 | Independent re-check of golden v2 (transfer/hold) and sign-off of the v1 oracle | Aya 2 | Wassim | P0 | in_review | — |

## v2

| ID | Task | Owner | Reviewer | Priority | Status | Depends on |
|---|---|---|---|---|---|---|
| PLT-02 | PostgreSQL repositories (network, snapshots) with tenant_tx; snapshot compile job | Wassim | Soultane | P1 | in_review | PLT-01 |
| PLT-03 | Job API: POST/GET/cancel + resumable SSE on JobStore | Wassim | Soultane | P1 | in_review | PLT-01 |
| PLT-04 | Outbox relay with idempotent consumers | Wassim | Soultane | P2 | in_review | PLT-03 |
| PLT-06 | Metrics coverage + OpenTelemetry traces (optional profile) | Wassim | Soultane | P2 | in_review | PLT-03 |
| PLT-08 | Backup/restore drill and rollback runbook | Wassim | Soultane | P2 | in_review | PLT-02 |
| PLT-09 | Fuel and geo provider adapters (tier 1-2) with ProviderStatus | Wassim | Soultane | P2 | in_review | PLT-02 |
| ENG-01 | Engine evaluates WorldSnapshotV2 natively (multi-day, minor units) keeping v1 goldens | Wassim | Soultane | P1 | in_review | PLT-01 |
| ENG-02 | Cache keys and deterministic replay store (LLM outputs stored) | Wassim | Soultane | P2 | in_review | ENG-01, PLT-02 |
| ENG-03 | Measure engine scale at 250 and 2,500 vehicles | Wassim | Soultane | P2 | in_review | ENG-01 |
| ENG-04 | Incident kinds v2 (driver unavailable, leg delay, site disruption) in the engine + incidents API for them (VEHICLE_BREAKDOWN storage/API delivered by ENG-05, D-31) | Wassim | Soultane | P1 | in_review | ENG-01 |
| ENG-05 | analysis.recover job handler on the worker + analyses API | Wassim | Soultane | P1 | in_review | PLT-03, ENG-01 |
| ENG-06 | Atomic decision approval: fresh-state validation, 409 STALE_SNAPSHOT, hash-chained records | Wassim | Soultane | P1 | in_review | PLT-02, ENG-05 |
| ENG-07 | FX-06: positioning-deadline cost (explicit obligation on empty last legs) | Wassim | Soultane | P2 | in_review | ENG-01 |
| AI-07 | Search-guided Gemini revision with baseline retention | Soultane | Aya 1 | P1 | in_review | AI-06 |
| AI-08 | Benchmark matrix at matched evaluation budgets + promotion gate report | Soultane | Aya 1 | P1 | in_progress | AI-07 |
| AI-09 | Pareto set, lexicographic tie-break, SearchCoverage, exhaustive certificate on small worlds | Soultane | Aya 1 | P1 | in_review | PLT-01 |
| AI-10 | Why-not (ContrastiveExplanation) + ActionAttribution + grounding check | Soultane | Aya 1 | P1 | in_review | AI-09 |
| AI-11 | My Plan backend (needs PlanSource OPERATOR contract change) | Soultane | Wassim | P1 | in_review | PLT-01 |
| AI-12 | Intake v2: IncidentDraft / ClarificationRequest for every kind | Soultane | Aya 1 | P2 | in_review | ENG-04 |
| AI-13 | Durable LLM reservations and global quota in PostgreSQL | Soultane | Wassim | P2 | in_progress | PLT-02 |
| AI-14 | Operator copilot: questions -> grounded answers or typed what-ifs | Soultane | Aya 1 | P2 | in_review | AI-10 |
| TEN-01 | App shell v2: org scope, auth routes, feature flags; real API mode never falls back to mocks | Aya 1 | Aya 2 | P1 | in_review | PLT-01 |
| TEN-02 | Identity: OIDC adapter behind IdentityPort, BFF secure session, permission dependency | Aya 1 | Wassim | P1 | in_review | PLT-02 |
| TEN-03 | Organizations and memberships API + UI | Aya 1 | Aya 2 | P1 | in_review | TEN-02 |
| TEN-04 | Network CRUD API + UI (If-Match versions) | Aya 1 | Aya 2 | P1 | in_review | TEN-02, PLT-02 |
| TEN-05 | Import: CSV/JSON upload -> validation job -> preview | Aya 1 | Aya 2 | P1 | in_review | PLT-03, TEN-04 |
| TEN-06 | Snapshot activation API + UI | Aya 1 | Aya 2 | P1 | in_review | TEN-05, PLT-02 |
| TEN-07 | Approval UI with stale-snapshot (409) handling | Aya 1 | Aya 2 | P1 | in_review | ENG-06 |
| TEN-08 | Driver acknowledgement links and notification records | Aya 1 | Aya 2 | P2 | in_review | ENG-06 |
| RES-03 | Safety envelope (absorbable delay per connection) | Aya 2 | Wassim | P2 | in_review | ENG-01 |
| RES-04 | Robust grid over uncertain repair durations (minimax regret) | Aya 2 | Soultane | P1 | in_review | ENG-05 |
| RES-05 | Vulnerability and robustness views on the graph | Aya 2 | Wassim | P2 | in_review | RES-02, RES-04 |
| RES-06 | Two-tenant negative tests (API + UI): IDOR, SSE, imports, jobs | Aya 2 | Wassim | P1 | in_review | TEN-03, PLT-03 |
| RES-07 | Grafana dashboards and alerts on TRACE metrics | Aya 2 | Wassim | P2 | in_review | PLT-06 |

## integration

| ID | Task | Owner | Reviewer | Priority | Status | Depends on |
|---|---|---|---|---|---|---|
| INT-01 | Integration slice (all four): import -> activate -> incident -> analysis -> why-not -> approve (stale check) -> audit; tenant B negative tests | Wassim | Aya 2 | P1 | in_progress | TEN-06, ENG-05, AI-10, RES-06, ENG-06 |

## Dependency graph (open tasks)

```mermaid
flowchart LR
  RES_08["RES-08<br/>Aya 2"]
  AI_06["AI-06<br/>Soultane"]
  TEN_09["TEN-09<br/>Aya 1"]
  RES_02["RES-02<br/>Aya 2"]
  INT_02["INT-02<br/>Aya 1"]
  PLT_01["PLT-01<br/>Wassim"]
  RES_01["RES-01<br/>Aya 2"]
  PLT_02["PLT-02<br/>Wassim"]
  PLT_03["PLT-03<br/>Wassim"]
  PLT_04["PLT-04<br/>Wassim"]
  PLT_06["PLT-06<br/>Wassim"]
  PLT_08["PLT-08<br/>Wassim"]
  PLT_09["PLT-09<br/>Wassim"]
  ENG_01["ENG-01<br/>Wassim"]
  ENG_02["ENG-02<br/>Wassim"]
  ENG_03["ENG-03<br/>Wassim"]
  ENG_04["ENG-04<br/>Wassim"]
  ENG_05["ENG-05<br/>Wassim"]
  ENG_06["ENG-06<br/>Wassim"]
  ENG_07["ENG-07<br/>Wassim"]
  AI_07["AI-07<br/>Soultane"]
  AI_08["AI-08<br/>Soultane"]
  AI_09["AI-09<br/>Soultane"]
  AI_10["AI-10<br/>Soultane"]
  AI_11["AI-11<br/>Soultane"]
  AI_12["AI-12<br/>Soultane"]
  AI_13["AI-13<br/>Soultane"]
  AI_14["AI-14<br/>Soultane"]
  TEN_01["TEN-01<br/>Aya 1"]
  TEN_02["TEN-02<br/>Aya 1"]
  TEN_03["TEN-03<br/>Aya 1"]
  TEN_04["TEN-04<br/>Aya 1"]
  TEN_05["TEN-05<br/>Aya 1"]
  TEN_06["TEN-06<br/>Aya 1"]
  TEN_07["TEN-07<br/>Aya 1"]
  TEN_08["TEN-08<br/>Aya 1"]
  RES_03["RES-03<br/>Aya 2"]
  RES_04["RES-04<br/>Aya 2"]
  RES_05["RES-05<br/>Aya 2"]
  RES_06["RES-06<br/>Aya 2"]
  RES_07["RES-07<br/>Aya 2"]
  INT_01["INT-01<br/>Wassim"]
  PLT_01 --> RES_02
  PLT_01 --> PLT_02
  PLT_01 --> PLT_03
  PLT_03 --> PLT_04
  PLT_03 --> PLT_06
  PLT_02 --> PLT_08
  PLT_02 --> PLT_09
  PLT_01 --> ENG_01
  ENG_01 --> ENG_02
  PLT_02 --> ENG_02
  ENG_01 --> ENG_03
  ENG_01 --> ENG_04
  PLT_03 --> ENG_05
  ENG_01 --> ENG_05
  PLT_02 --> ENG_06
  ENG_05 --> ENG_06
  ENG_01 --> ENG_07
  AI_06 --> AI_07
  AI_07 --> AI_08
  PLT_01 --> AI_09
  AI_09 --> AI_10
  PLT_01 --> AI_11
  ENG_04 --> AI_12
  PLT_02 --> AI_13
  AI_10 --> AI_14
  PLT_01 --> TEN_01
  PLT_02 --> TEN_02
  TEN_02 --> TEN_03
  TEN_02 --> TEN_04
  PLT_02 --> TEN_04
  PLT_03 --> TEN_05
  TEN_04 --> TEN_05
  TEN_05 --> TEN_06
  PLT_02 --> TEN_06
  ENG_06 --> TEN_07
  ENG_06 --> TEN_08
  ENG_01 --> RES_03
  ENG_05 --> RES_04
  RES_02 --> RES_05
  RES_04 --> RES_05
  TEN_03 --> RES_06
  PLT_03 --> RES_06
  PLT_06 --> RES_07
  TEN_06 --> INT_01
  ENG_05 --> INT_01
  AI_10 --> INT_01
  RES_06 --> INT_01
  ENG_06 --> INT_01
```
