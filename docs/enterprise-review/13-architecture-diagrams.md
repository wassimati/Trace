# 13 — Part XII: architecture diagrams (Mermaid)

All diagrams describe the **proposed** product unless titled "current". Flowchart syntax is used
for portability (GitHub renders it); C4 levels are labelled in titles.

## 1. Current system (as implemented, main @ 2720a44)

```mermaid
flowchart LR
  U[Browser: React SPA] -->|same origin /api, X-Trace-Session| API[FastAPI app]
  API --> SVC[TraceService<br/>asyncio tasks per run]
  SVC --> ORCH[agents.orchestrator.run_recovery]
  ORCH --> INT[intake regex / Gemini]
  ORCH --> REC[recovery: greedy, beam search, ranking]
  ORCH --> STR[strategist Gemini, optional]
  REC --> ENG[engine: DeterministicEngine<br/>graph, validator, causal]
  STR -->|typed plans| ENG
  SVC --> DB[(SQLite: sessions, runs, events, scenarios)]
  SVC --> W[(demo_mini.json<br/>one immutable world)]
  STR -.->|free tier| GEM[Gemini API]
```

## 2. C4 level 1 — system context (proposed)

```mermaid
flowchart TB
  disp([Dispatcher / Ops manager]) --> TRACE
  drv([Driver]) -->|ack link / vendor app| TRACE
  TRACE[TRACE<br/>recovery-decision layer]
  TRACE -->|imports, file drops| TMS[Customer TMS / Excel]
  TRACE -->|positions, duty state| TEL[Telematics: Webfleet / Samsara / Geotab]
  TRACE -->|OIDC| IDP[Identity provider]
  TRACE -->|optional, paid data-protected tier for real data| LLM[LLM provider]
  TRACE -->|optional| FUEL[Fuel price open data FR/ES]
  TRACE -->|email/SMS| NOTIF[Notification providers]
```

## 3. C4 level 2 — containers

```mermaid
flowchart LR
  SPA[SPA React/Vite] -->|HTTPS, cookie session| API
  subgraph App[One codebase, one image]
    API[API process<br/>FastAPI: identity, network, imports,<br/>runs/jobs, decisions, SSE]
    WRK[Worker processes<br/>runs, N-1 scans, robust grids,<br/>snapshot compile, connectors, outbox relay]
  end
  API --> PG[(PostgreSQL + RLS<br/>records, snapshots, jobs, outbox, audit)]
  WRK --> PG
  API --> RD[(Redis<br/>queue, rate limits, LLM quota, cache)]
  WRK --> RD
  WRK --> OBJ[(Object storage<br/>import files, large snapshots)]
  API --> OBJ
  WRK --> LLM[LLM API]
  WRK --> TEL[Telematics APIs]
```

## 4. Module boundaries inside the monolith

```mermaid
flowchart TB
  identity --> network
  ingestion --> network
  network --> snapshots
  snapshots --> engine
  engine --- port{{EnginePort}}
  recovery --> port
  agents --> recovery
  runs --> agents
  runs --> recovery
  decisions --> runs
  decisions --> notifications
  classDef pure fill:#e8f0ec,stroke:#356859
  class engine,recovery pure
```
Pure modules (no I/O): `engine`, `recovery`. Everything else may do I/O through its own tables.

## 5. Data model

See the ER diagram in [05 §2](05-domain-model-and-world-snapshots.md#relationships).

## 6. Identity and authorisation

```mermaid
sequenceDiagram
  participant B as Browser
  participant A as API (BFF)
  participant I as IdP (OIDC)
  participant P as Postgres
  B->>A: GET /login
  A->>I: authorization code + PKCE
  I-->>A: code → tokens (sub, org claim, MFA)
  A->>A: map sub→user, org→tenant, load role permissions
  A-->>B: HTTP-only session cookie
  B->>A: POST /recovery/approve (cookie)
  A->>A: require permission recovery.approve and amount ≤ approval_limit_eur and site ∈ site_ids
  A->>P: BEGIN; SET LOCAL app.tenant_id; INSERT decision + outbox; COMMIT
```

## 7. Tenant isolation layers

```mermaid
flowchart LR
  R[Request] --> AU[AuthN: OIDC session]
  AU --> TC[TenantContext from principal<br/>never from path/body]
  TC --> PZ[Permission check<br/>RBAC + site + approval limit]
  PZ --> RP[Repository: WHERE tenant_id AND id]
  RP --> RLS[Postgres RLS FORCE<br/>tenant_id = current_setting]
  TC --> JB[Job payload tenant_id] --> RLS
  TC --> CK[Cache key prefix t:tenant]
  TC --> TL[AI tools bound to tenant snapshot]
```

## 8. Event flow (outbox, no broker)

```mermaid
flowchart LR
  TX[Business transaction] -->|same commit| OB[(outbox)]
  OB --> RL[Relay worker<br/>SKIP LOCKED]
  RL --> Q[(job queue)]
  Q --> C1[Snapshot compiler]
  Q --> C2[Notification sender]
  Q --> C3[Incident rules]
  Q --> C4[Audit fan-out]
  C1 -->|network.snapshot_ready| OB
```

## 9. Simulation and recovery pipeline

```mermaid
flowchart LR
  INC[Incident] --> SNAP[Pin snapshot hash]
  SNAP --> IMP[engine.impact: no action]
  IMP --> GEN[Candidate generation<br/>greedy · beam search · operator plan · LLM ideas]
  GEN --> EVAL[engine.evaluate each<br/>hard violations / metrics / evidence]
  EVAL --> ROB[Robust grid on top-k]
  ROB --> PAR[Pareto set + tie-breaks]
  PAR --> EXP[Explain: proof card, why-not, attribution]
  EXP --> DEC[Human decision → ledger]
```

## 10. AI layer

```mermaid
flowchart TB
  TXT[Free text / telemetry alert] --> IN[Intake agent<br/>structured output → Incident or Clarification]
  IN -->|ids validated against snapshot| ORC[Orchestrator state machine]
  ORC --> SR[Search proposals top-k + rejection evidence]
  SR --> ST[Strategist LLM<br/>reads top-k + binding constraints,<br/>proposes typed improvements]
  ST -->|typed actions only| V[Engine verification]
  V -->|violations as structured feedback, ≤2 rounds| ST
  V --> RANK[Ranking]
  RANK --> EXPL[Explainer LLM<br/>must cite evidence ids; ungrounded sentences dropped]
  Q[(Global + per-tenant LLM quota)] -.-> IN & ST & EXPL
```

## 11. Fuel (scoped as recommended in 06)

```mermaid
flowchart LR
  OD[FR / ES open fuel price data] --> ING[Ingestion job hourly]
  ING --> FP[(fuel_prices by station, ts)]
  FP --> COST[Cost model: fuel € per km per vehicle<br/>uses avg regional price]
  COST --> EVAL[engine.evaluate deadhead & detour costs]
  FP -.-> RP[Optional: refuel-stop advisor on a fixed route<br/>separate from recovery ranking]
```

## 12. Deployment

```mermaid
flowchart TB
  GH[GitHub Actions<br/>lint · test · contracts · build image · scan · e2e] --> REG[(Container registry)]
  REG --> STG[Staging: api + worker]
  STG -->|manual promote| PRD[Production EU region]
  subgraph PRD
    LB[HTTPS load balancer] --> API1[api x2]
    API1 --> PGm[(Managed Postgres, PITR)]
    W1[worker xN, autoscale on queue depth] --> PGm
    API1 --> RDm[(Managed Redis)]
    W1 --> RDm
  end
  DEMO[Demo tenant: free host, SQLite, synthetic, reset nightly]
```
