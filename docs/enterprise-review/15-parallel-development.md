# 15 — Part XIV: parallel development for four equal members (no tickets yet)

Ownership is by **capability area**, not seniority. Each area has one owner and one named
reviewer (rotate reviewers so knowledge spreads). Shared contracts are frozen before
parallel work starts, exactly as `EnginePort` v1 was.

## 1. Capability areas (proposal — rebalance as you see fit)

| Area | Natural owner (from sprint-1 experience) | Produces | Consumes |
|---|---|---|---|
| Engine v2 & snapshots (input model, driving time, capacity vector, end-of-horizon, snapshot compiler) | Wassim | `WorldSnapshot` v2 schema, engine results | operational records |
| Platform (Postgres, jobs/worker, outbox, identity integration, tenancy/RLS, CI/CD, deploy) | Wassim **+ shared**, to avoid overload: split identity/tenancy to a second owner if hours allow | APIs' plumbing, `TenantContext`, job API | — |
| Decision intelligence (search, multi-objective ranking, N-1 scan, robust grid, attribution, why-not) | Soultane | `recovery/` functions over `EnginePort`; result schemas for scans/robustness | snapshots, engine |
| AI layer (intake, strategist redesign, explainer, quota, evaluation harness) | Soultane | agent outputs as typed objects; benchmark reports | recovery tools |
| Product UX (navigation, Today, incident workspace extensions, My-plan composer, approvals, imports UI, settings) | Aya 1 | screens; API client | all APIs |
| Graph & resilience visualisation (fragility overlay, Pareto/robustness views, timeline, evidence), **independent verification** (oracles v2, property tests, e2e, isolation tests) | Aya 2 | visual components; oracle cases; test suites | scan/robustness/scenario schemas |

Imports/connectors (CSV templates, validation UI + backend) is a good **shared** item between
Aya 1 (UI, templates) and Wassim (backend, compile), with Aya 2 verifying validation rules.

## 2. Interfaces to freeze before parallel work (in order)

1. **`WorldSnapshot` v2 schema** + v1→v2 adapter + 3 example snapshots (demo, a 50-vehicle
   synthetic, an invalid one). Unblocks engine, recovery, verification, UI fixtures.
2. **Result schemas**: `ScenarioMetrics` v2 (separate objectives), `VulnerabilityReport`,
   `RobustnessReport`, `Attribution`, `ContrastiveExplanation` — Pydantic, exported through
   the existing contracts pipeline, with fixtures labelled `FIXTURE`.
3. **Job API**: `POST /jobs` kinds (run, scan, robust), `GET /jobs/{id}`, event stream —
   generalising today's runs API (keep `/runs` as an alias).
4. **TenantContext** contract: how every module receives tenant + principal; the isolation
   test harness.
5. **Import contract**: template columns per entity + validation error format.

## 3. Dependency graph between areas

```mermaid
flowchart LR
  S[Snapshot v2 schema] --> E[Engine v2]
  S --> R[Decision intelligence]
  S --> V[Verification oracles v2]
  E --> R
  R --> A[AI layer]
  RS[Result schemas] --> UI[Product UX]
  RS --> G[Resilience visualisation]
  R --> RS
  J[Job API + worker] --> UI
  J --> R
  T[TenantContext + identity] --> J
  T --> UI
  I[Import contract] --> UI
  I --> C[Snapshot compiler]
  C --> S
```

Critical path: **Snapshot v2 schema → engine v2 → decision intelligence → result schemas.**
UI and visualisation proceed in parallel on labelled fixtures from day one.

## 4. Integration rules (keep what worked in sprint 1)

- Contracts change only through the existing procedure (announce → Pydantic → `make
  contracts` → commit generated files → decision record).
- An engine rule change requires a new oracle case written by someone other than its
  implementer.
- Feature flags for every new module; `main` always demo-able in deterministic mode.
- Integration checkpoint twice a week: merge to an integration branch, full CI + e2e + demo
  walkthrough, then `main`.
- Each area keeps its own directory, as today (`CLAUDE.md` ownership table extended).
