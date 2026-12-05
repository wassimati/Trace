# 14 — Part XIII: migration from the current implementation (without destroying work)

Principles: the engine, its oracle and its contracts are not rewritten; every step is
additive, shippable, and reversible; the hackathon build stays runnable throughout (tag it).

## Phase 0 — Stabilise what exists (≈ 1–2 days, prerequisite for everything)
1. Finish the paused integration items in a local integration worktree (since merged as PR #4) (benchmarks endpoint, CI pin,
   benchmark metadata) — review, merge, tag a stable release.
2. Fix A1 (orphaned runs on restart), A2 (status column), A3 (session TTL + rate limit),
   A4 (persisted LLM counter); investigate A9 (Linux-flaky tests) with full logs.
3. Doc pass (01 §5 contradictions).
Gate: CI green on GitHub (requires `gh`/web access to confirm), Docker image built and smoke
tested.

## Phase 1 — Engine input model v2, still single-tenant (≈ 1–2 weeks)
1. Add `schema_version` to `World`; introduce `WorldSnapshot` v2 fields additively: epoch +
   absolute minutes, horizon, kg/m³ capacity, site timezone/coordinates (optional), per-
   customer penalty models, driver duty state. v1 fixtures load through an adapter → golden
   tests unchanged.
2. Engine: capacity vector, driving-time counters (simplified 561/2006), end-of-horizon
   position penalty — each behind its own decision record and new **independent** oracle cases
   (hand-computed by a different team member, as today).
3. Multi-objective metrics reported separately; Pareto view; resilience-aware tie-break
   (proposal in `docs/decisions.md`, not silently changed).
4. N-1 scan + robust grid as `recovery/` functions over `EnginePort` (no engine change).
Gate: all v1 goldens pass; new v2 goldens pass; benchmark re-run and published.

## Phase 2 — Persistence and execution (≈ 1–2 weeks)
1. PostgreSQL via SQLAlchemy/SQLModel + Alembic; keep SQLite for tests if cheap (or Postgres
   in CI via service container).
2. Job table / light queue + one worker process (same image); runs and scans become jobs;
   in-process tasks removed. Outbox table + relay.
3. Snapshot store (content-hashed, immutable); runs pin snapshot hashes.
Gate: kill -9 the worker mid-run → run resumes or fails cleanly; replay test (same snapshot +
engine version → identical result hash).

## Phase 3 — Tenancy, identity, onboarding (≈ 2–3 weeks)
1. OIDC login (managed provider behind `IdentityPort`), organisations, memberships, roles.
2. `tenant_id` on every table, RLS with FORCE, non-owner DB role; isolation test suite (04 §4).
3. Network module + CSV/XLSX import with validation + preview; snapshot compiler.
4. The anonymous sandbox stays as a **demo tenant** (public, synthetic, reset nightly) — the
   current session model becomes "demo mode", not deleted.
Gate: two-tenant isolation suite green; a non-developer imports a 50-vehicle network from the
templates.

## Phase 4 — Close the loop (≈ 2 weeks)
Approval with staleness check (`409`), decision ledger, notifications via outbox (email/SMS),
driver acknowledgement link, outcome capture.

## Phase 5 — Live data (per design partner)
Telematics adapter (one vendor first), ETA-drift rules → proposed incidents, adaptive re-plan
with churn penalty, calibration loop.

## What is preserved, explicitly

| Asset | Fate |
|---|---|
| `engine/*`, `EnginePort` v1 | kept; v2 input via adapter; port extended only additively (v2 port alongside v1 if needed) |
| Golden oracle + practice | kept; extended with v2 cases by a different author |
| Typed actions | kept; new action types added to the union (e.g. `SwapDriver`) |
| Contracts pipeline | kept; Alembic added beside it |
| UI workspace, graph, Scenario Lab, proof card, guided flow | kept; extended panels |
| Sessions sandbox | becomes the demo tenant |
| SQLite | test/demo only |

## Rollback

Every phase ends with a tag; migrations are expand/contract (add columns/tables first, switch
reads, remove old later); feature flags for Pareto view, N-1, robust grid, AI strategist;
the v1 demo world and deterministic mode remain runnable at every tag.
