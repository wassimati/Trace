# Roadmap

Status: **plan.** Four equal contributors (Aya 1, Aya 2, Soultane, Wassim), each owning a
module; nobody owns the project. Ticket families, not numbers: ENG-\* and PLT-\* (Wassim), AI-\*
(Soultane), TEN-\* (Aya 1), RES-\* (Aya 2), INT-\* (shared). The ticket inventory is
`tasks.json` in this folder; feature details are in `FEATURE_SPECS.md`, AI work in `AI_PLAN.md`,
gates in `GATES.md`.

## Deadline and what is submitted

The hackathon deadline is **2026-12-07 05:00 UTC**. The submission is the **stabilised demo**
(deterministic engine, verified recovery plans, evidence, honest benchmark) **plus this roadmap**.
The platform described below is months of work. None of it may destabilise the demo: after the
demo freeze, only stabilisation fixes go to the demo profile, and every PR to `main` must keep
`make check` and the demo smoke test green.

```mermaid
flowchart LR
  P0["Phase 0<br/>Stabilisation<br/>(in review, PR 4)"] --> P1["Phase 1<br/>Contracts + foundation<br/>(this branch)"]
  P1 --> W1["Wassim<br/>engine + platform"]
  P1 --> W2["Soultane<br/>AI + decision"]
  P1 --> W3["Aya 1<br/>tenant operations"]
  P1 --> W4["Aya 2<br/>resilience + verification"]
  W1 --> P3["Phase 3<br/>Integration slice<br/>(all four)"]
  W2 --> P3
  W3 --> P3
  W4 --> P3
  P3 --> P4["Phase 4<br/>Hardening + release"]
```

---

## Phase 0: stabilisation (in review, PR #4)

Done and **in review** in PR #4: interrupted runs failed at
startup with a terminal event, atomic run admission and session limits, durable LLM quota, CI
tool pin, `/api/benchmarks/latest` served, benchmark metadata recorded, documentation reconciled
with the real benchmark and endpoint status. FX-06 is kept open and tracked as an engine v2
ticket (`ENG-07` in `docs/decisions.md`).

Exit gate: Phase 0 gate in `GATES.md`, approved by a reviewer who is not the author.

## Phase 1: contracts and foundation (this branch)

Goal: give the four workstreams one frozen set of contracts and the shared plumbing, without
changing demo behaviour.

- v2 contracts in `backend/app/domain/v2/`: `TenantContext`, `WorldSnapshotV2`,
  `IncidentDraft`, `ClarificationRequest`, `RecoveryAction`, `RecoveryPlan`,
  `ScenarioMetricsV2`, `ScenarioDetail`, `VulnerabilityReport`, `RobustnessReport`,
  `ParetoResult`, `SafetyEnvelope`, `ContrastiveExplanation`, `ActionAttribution`,
  `SearchCoverage`, `JobRequest`, `JobView`, `JobEvent`, `ImportValidationReport`,
  `DecisionApprovalRequest`, `DecisionRecord`, `FuelPriceObservation`, `ProviderStatus`.
- Generated OpenAPI, TypeScript types and `FIXTURE`-labelled examples, through `make contracts`.
- Documentation: these four files and `tasks.json`.
- `EnginePort` v1 stays frozen; v2 is additive.

Exit gate: contract-freeze gate in `GATES.md` (one approval per consuming member).

## Phase 2: four parallel workstreams

Each workstream works on fixtures first, behind feature flags, and depends on the others only
through the frozen contracts. Order inside a workstream is by dependency, not by date.

### Wassim: engine and platform (ENG-\*, PLT-\*)
- `WorldSnapshotV2` compiler and v1 → v2 adapter; engine v2 inputs (absolute time, capacity
  vector, duty state, end-of-horizon and repositioning cost for FX-06).
- Durable jobs (`JobRequest` / `JobView` / `JobEvent`): leases, retries, cancellation, resumable
  events, transactional outbox; CPU worker processes.
- PostgreSQL repositories and Alembic migrations (expand/contract); row-level security with a
  non-owner database role.
- Fuel and geography tier 1 (travel matrix and cost model in the snapshot), provider adapters
  and `ProviderStatus`; CI gates, container, backup scripts.

### Soultane: AI and decision intelligence (AI-\*)
- Candidate pool with baseline retention; `SearchCoverage` and the small-world exhaustive
  certificate.
- `ParetoResult` with tie-break; `ContrastiveExplanation`; `ActionAttribution`; minimal
  intervention; My Plan backend.
- Search-guided Gemini revision with typed read-only tools and budgets (`AI_PLAN.md` (c)).
- Benchmark matrix at matched budgets with new held-out cases and the pre-registered promotion
  gate (`AI_PLAN.md` (d), (e)).
- Grounded explanations with a checker; intake v2 (`IncidentDraft`, `ClarificationRequest`).

### Aya 1: tenant operations (TEN-\*)
- Identity integration behind an identity port; organisations, memberships, roles, site scope
  (`TenantContext`).
- Network records CRUD (sites, vehicles, drivers, trips, legs, consignments) and the app shell
  and navigation.
- CSV/XLSX import with mapping, validation and preview (`ImportValidationReport`), coordinated
  with Wassim for the compile step.
- Approval UI and API flow (`DecisionApprovalRequest`, 409 on stale state), `DecisionRecord`
  history, driver acknowledgement links.

### Aya 2: resilience and verification (RES-\*)
- N-1 vulnerability scan with clustering and parameter sensitivity (`VulnerabilityReport`).
- `SafetyEnvelope` and robust grid (`RobustnessReport`), coordinated with Soultane on the
  candidate pool.
- Graph and comparison views (fragility overlay, Pareto, robustness, why-not, My Plan composer).
- Independent oracles and v2 golden cases (never generated by the engine), property tests,
  end-to-end tests, two-tenant negative tests, observability dashboards for metrics that
  actually exist.

```mermaid
flowchart TD
  C["Frozen v2 contracts"] --> S["WorldSnapshotV2 compiler<br/>(Wassim)"]
  C --> J["Jobs + worker<br/>(Wassim)"]
  C --> T["TenantContext + identity<br/>(Aya 1)"]
  S --> E["Engine v2 inputs<br/>(Wassim)"]
  E --> R["Candidate pool, Pareto, why-not<br/>(Soultane)"]
  E --> V["N-1 scan, envelope, robust grid<br/>(Aya 2)"]
  R --> V
  R --> A["Search-guided revision + benchmark<br/>(Soultane)"]
  T --> I["Import + validate + preview<br/>(Aya 1)"]
  I --> S
  J --> R
  J --> V
  T --> P["Approval + decision records<br/>(Aya 1)"]
  O["Oracles + goldens + e2e<br/>(Aya 2)"] --> X["Integration slice"]
  P --> X
  V --> X
  A --> X
```

Critical path: frozen contracts → snapshot compiler → engine v2 inputs → candidate pool →
scan and robustness. UI work proceeds in parallel on `FIXTURE` data.

## Phase 3: integration slice (all four, INT-\*)

One end-to-end slice that needs every workstream:

1. Aya 1: sign in, create organisation, import a synthetic network, validate and preview.
2. Wassim: compile and activate the snapshot; run scan and recovery as durable jobs.
3. Aya 2: vulnerabilities and robustness shown; independent oracle checks on the results.
4. Soultane: compare verified plans, why-not, My Plan, grounded explanation.
5. Aya 1: approve with fresh-state validation; stale approval returns 409.

Repeated with a **second tenant**: negative tests prove that tenant B cannot read, list, stream or
approve anything of tenant A (API and database level).

Exit gate: integration gate in `GATES.md`, one approval per workstream.

## Phase 4: hardening and release

- Load targets in `GATES.md` §2 measured for the classes that are in scope; failures reported.
- Backup and restore drill, rollback rehearsal, secret scan, label review (real vs synthetic).
- AI promotion gate run on held-out cases; AI enabled by default only if it passes.
- Deployment only on team-approved free infrastructure, and only described once it exists and
  passes the smoke test.

Exit gate: release gate in `GATES.md`.

## Explicitly out of scope until a team decision

Paid AI or routing providers; real customer data on the Gemini free tier; native driver app;
live telemetry and adaptive re-planning (needs an approved data source); Kafka, Kubernetes or a
microservice split; any claim of production scale, savings or optimality without evidence.
