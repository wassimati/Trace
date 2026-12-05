# 02 — Architecture assessment of the current code (main @ 2720a44)

Severity: **H** = breaks correctness or availability in realistic use · **M** = blocks scaling or
a likely product direction · **L** = hygiene.

## 1. Strengths worth protecting

1. **A pure, deterministic engine behind a frozen port.** `recovery/ports.py:EnginePort`
   (sync, 4 methods) separates "who proposes" from "what is true". `DeterministicEngine`
   works on frozen Pydantic models and forks state per scenario
   (`engine/interventions.py:fork/apply_actions`), so scenarios cannot leak into each other.
   This is the property every future direction depends on (replay, audit, stress tests,
   multi-tenant workers). **Keep unchanged.**
2. **Proposal ≠ verification, enforced by types.** The LLM can only emit `RecoveryAction`
   union members (`domain/actions.py`); the engine evaluates them; nothing generated is
   executed. This is the right answer to the LLM-planning literature (Kambhampati et al.,
   "LLM-Modulo", ICML 2024).
3. **An independent oracle.** Golden values were hand-computed by a different person
   (`docs/golden/demo_worked.md`) and are compared with the engine — rare in hackathon code,
   and the strongest credibility asset in front of technical judges.
4. **Contracts as code.** Pydantic → OpenAPI → generated TS types, with a CI check
   (`make contracts-check`). Four people shipped in parallel with few integration bugs
   because of this.
5. **Honesty labels.** `origin: ENGINE | FAKE_ENGINE | FIXTURE`, `World.synthetic:
   Literal[True]`, planned endpoints returning 501. Keep this discipline in any v2.
6. **Bounded AI.** Call caps, timeouts, deterministic fallback with an explicit
   `LLM_DEGRADED` event (`agents/orchestrator.py`, `agents/budget.py`).

## 2. Findings

| # | Sev | Where | Finding | Consequence | Recommended correction |
|---|---|---|---|---|---|
| A1 | H | `api/service.py:create_run` / `persistence/repository.py:active_runs` | Runs are in-process asyncio tasks. A restart during a run leaves it non-terminal in SQLite forever; there is no startup reconciliation. `active_runs` counts it. | That session gets `429 RATE_LIMITED` on every future run; after 8 orphans the whole app refuses runs. | On startup mark non-terminal runs `FAILED` ("interrupted by restart") with a terminal event. ~1 h, regression test with a pre-seeded DB. |
| A2 | M | `repository.py:active_runs` | Loads and parses **every** run's JSON blob on every `POST /runs`. Run status is not a column. | O(total runs) per request; degrades with history. | Add `status` column + index; count with SQL. |
| A3 | M | `routes_sessions.py:create_session`, `persistence/db.py` | `POST /sessions` is unauthenticated and unlimited; sessions and runs are never expired. | Disk growth / easy flooding of a public demo. | Global rate limit + TTL cleanup (e.g. delete sessions idle > 24 h at startup and hourly). |
| A4 | M | `agents/budget.py:DailyLimit` | LLM daily cap is in memory, per process. | A restart resets the counter → the free-tier daily cap can be exceeded by the app's own accounting. | Persist the counter (SQLite row keyed by UTC date). |
| A5 | M | `api/service.py:SEED_WORLD`, `domain/world.py:World` | One immutable world per deployment; runs store `world_id/version` but not the world itself. | No path to per-company networks; a changed world cannot be replayed. | World repository keyed by (owner, world_id, version), content-hashed, immutable versions; runs reference the hash. |
| A6 | M | `domain/world.py` (`Minute` 0–1440) | Single-day minute timeline, no dates/timezones. | Overnight trips, multi-day plans, real timetables impossible. | Introduce absolute timestamps (UTC epoch minutes + tz on locations) in a v2 model; keep minute-of-day as a derived view for the current UI. |
| A7 | M | `engine/simulator.py` objective | One scalar € objective; end of horizon has no value (an empty repositioning leg 260 min late costs €0 — FX-06). Resources ending out of position are free. | Feasible-but-operationally-bad plans can win; the decision surface is easy to game. | Add an explicit end-of-day state penalty (vehicle/driver not at next-day start location) and report multiple objectives separately before scalarising. Business decision — record in `docs/decisions.md`. |
| A8 | M | `agents/strategist.py` | Single-shot prompt with tool results pasted in; no native function calling; revision round not exercised in the benchmark (1 call per case). | The LLM path adds little measurable value (benchmark: €3,075 in 12/14 cases). | Give the strategist the engine's *rejection evidence* and the search's top-k as context and ask it to improve on them, or reposition the LLM to intake + explanation + operator dialogue, where it already works. |
| A9 | M | Linux CI | Frontend suite flaky on Linux (1 of 3 runs: 13 failures, log not captured). | Red CI erodes trust; merges stall. | Capture full logs over N runs, find the timing-sensitive tests (staggered reveal/guided flow were added recently). |
| A10 | M | `.github/workflows/ci.yml` | `astral-sh/setup-uv@v10` does not resolve (no floating major tag). | Backend + contracts CI jobs cannot start on GitHub. | Pin `@v10.4.2` (fix exists locally, unmerged). |
| A11 | L | Docs (see 01 §5) | README, architecture, adapter docstring contradict the benchmark. | Judges reading docs see stale claims. | Doc pass. |
| A12 | L | `api/service.py` | DB calls are sync on the event loop under an `RLock`. | Fine at demo scale; latency spikes under concurrency. | Acceptable until there is a real load test. Do not pre-optimise. |

## 3. Hidden assumptions in the current design

1. The network is **known and correct** at decision time. Real data is late, partial, wrong.
2. **One incident at a time**, one vehicle, repair duration known or "unknown = cancel".
3. **Deterministic durations.** No travel-time variance, no loading variance.
4. **Every recommendation is executable instantly** and is never contradicted by humans,
   drivers or customers.
5. **The € cost model is the business's real utility.** Real penalty structures are
   contract-specific (per customer, per lane), often non-monetary (GDP temperature
   excursions, customer relationship).
6. **The fixture's minutes and distances are the travel model.** No road network, traffic or
   driving-time law.

None of these are bugs for a hackathon; all of them are product risks for a real customer.

## 4. Reuse map

| Keep unchanged | Extend | Redesign before "real company" use |
|---|---|---|
| `EnginePort` and the engine's evaluation contract; `engine/causal.py`; typed actions; golden-oracle practice; contracts pipeline; honesty labels | `domain/world.py` (absolute time, weight/volume, vehicle capabilities, driving-time rules, coordinates); `recovery/search.py` (multi-objective ranking, budgets); `agents/` (function calling, persisted quota); persistence (status columns, retention) | Data ingestion (does not exist); identity and tenancy (does not exist); world versioning/snapshots (A5); run execution model (A1, in-process tasks) |

## 5. What does *not* need changing even for a SaaS direction

- A modular monolith is still the right shape for 1–50 tenants. The engine is CPU-bound and
  embarrassingly parallel per scenario; it needs **worker processes**, not microservices.
- SQLite → PostgreSQL is needed the day there is more than one app instance or real tenant
  data, not before.
- The engine does not need a rewrite. It needs a richer input model (A6) and a richer
  objective (A7); both are additive to the simulator's structure (`_schedule`, `_outcomes`).
