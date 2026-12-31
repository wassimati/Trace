# 01 — Current state: what TRACE actually is (verified 2026-12-05)

Evidence base: `origin/main` at **2720a44** (merge of PR #3, 2026-12-04 23:20 UTC), read with
`git show` / `git grep` only. No working file was changed for this review.

## 1. Repository state

| Ref | Tip | Commits not in `main` |
|---|---|---|
| `origin/main` | 2720a44 | — |
| `origin/feat/wassim-core-backend` | 6457a08 | 0 |
| `origin/feat/soultane-ai-agents` | fc2be40 | 0 |
| `origin/feat/aya2-graph-visualization` | 8a1641e | 0 |
| `origin/fe-02-api-client` | f9a488f | 0 |
| `origin/feat/aya1-product-ui` | 81d6f30 (foundation) | 0, never used |

Every team branch is merged. Work that is **not** on `main` (local only, unpushed, in
a local integration worktree (since merged as PR #4), branch `integration/stable-v0.2`, uncommitted):

- `GET /api/benchmarks/latest` implementation + 5 tests (on `main` it still answers 501).
- CI fix: `astral-sh/setup-uv@v10` → `@v10.4.2`. No floating `v10` tag exists in that action's
  repository (checked with `git ls-remote`), so the backend and contracts jobs on GitHub very
  probably fail to start. Unconfirmed against GitHub logs (`gh` not authenticated).
- Benchmark run metadata in `bench/run.py`, `ENGINE_VERSION` constant, Dockerfile copies
  `bench/results`.

These were paused by this review's "do not implement" rule. They are not lost.

There are no `docs/advanced-sprint/` or `docs/architecture-v2/` directories anywhere: those
were requested earlier but never written.

## 2. Verified numbers

| Check | Result | How |
|---|---|---|
| Backend tests | 186 passed | `make check`, macOS, candidate = main + benchmark endpoint |
| Frontend tests | 234 passed | same; on Linux (node:24, amd64) 2 of 3 runs passed 234/234, one run had 13 failures whose log was not captured (filtered output). **Status: flaky on Linux, cause not yet identified** |
| Contracts | in sync | `make contracts-check` |
| Golden oracle | 6 engine-vs-oracle comparisons pass | `backend/tests/golden`, `backend/tests/engine` |
| Benchmark | `bench/results/20261204T231419Z.json`, origin ENGINE, model `gemini-3.1-flash-lite`, 14 cases | committed by Soultane (fc2be40) |

Benchmark content (read from the file, not re-run): deterministic bounded search ≤ best LLM
plan in all 14 cases (better in 13, tie in 1: `no_eligible_truck`, where nothing helps). The
LLM produced **exactly one plan per case, with one call (~1.9k input / ~110–310 output
tokens) and no revision round**. Its plan scored **€3,075 in 12 of 14 cases**, whatever the
repair time or constraints, which suggests the same plan was proposed almost every time and
that the case context barely influenced it. It is worse than doing nothing in 3 cases
(`repair_10_slack` €3,075 vs €0; `repair_30` and `loose_deadlines` €3,075 vs €3,000).
Nothing was infeasible, so the verifier never had to reject or correct the LLM. Greedy is
worse than no action in 2 cases (`repair_10_slack` €1,660 vs €0; `heldout_slow_transfer`
€4,660 vs €3,300). Expanded search (1,000 sims) beats bounded search (100) in 2 cases
(€75 vs €160), so the bounded search is demonstrably not optimal.

**Implication:** today the LLM adds value in *understanding text* (intake 5/5 including
clarification) and explanation, not in optimisation. Any pitch that says "AI finds better
recoveries" is contradicted by the team's own data.

## 3. Capability inventory

Legend: ✅ implemented & verified · 🟡 implemented, unverified · 🟠 partial · 🧪 synthetic/mock
only · 📄 documented, not implemented · ❌ missing

### Core decision engine (the real asset)

| Capability | Status | Evidence |
|---|---|---|
| Deterministic temporal simulator | ✅ | `backend/app/engine/simulator.py` (`DeterministicEngine`, 735 lines); golden tests |
| Dependency graph (vehicle/driver/transfer edges, cycles, topo order) | ✅ | `engine/graph.py` (`build_dependency_graph`, `world_graph`) |
| Typed recovery actions (reassign, transfer, hold) + validation | ✅ | `domain/actions.py`, `engine/interventions.py`, `engine/validator.py` |
| Hard violations vs soft penalties, single € objective | ✅ | `simulator.py` metrics; `domain/results.py:ScenarioMetrics` |
| Causal evidence chains, overlays | ✅ | `engine/causal.py` (`EventLog`, `causal_paths`, `scenario_overlay`) |
| Greedy + bounded beam search + ranking | ✅ | `recovery/greedy.py`, `recovery/search.py` (`HOLD_STEPS`, beam), `recovery/scoring.py` |
| Run state machine with deterministic fallback | ✅ | `agents/orchestrator.py` (`run_recovery`); CPU work via `asyncio.to_thread` |
| Free-text intake with clarification | ✅ (regex path) / 🟡 (LLM path) | `agents/intake.py` (`regex_draft`, `validate`, `investigate`) |
| Gemini strategist | 🟡 run live once by Soultane (benchmark); docstring still says "NOT YET VERIFIED" | `agents/gemini_adapter.py`, `agents/strategist.py` — prompt-stuffed tool results, **no native function calling** |
| Quota guard | 🟠 per-process, in-memory `DailyLimit`; resets on restart | `agents/budget.py` |
| Benchmark endpoint | 📄 on main (501); 🟡 implemented locally, unmerged | `api/routes_runs.py` |

### Product / platform capabilities asked about in §6

| Capability | Status | Evidence |
|---|---|---|
| Registration, login/logout, authentication | ❌ | `git grep -iE "login|password|jwt|oauth|oidc"` on `backend/app` and `web/src`: 0 hits |
| Roles, permissions | ❌ | 0 hits |
| Organizations, multi-tenancy | ❌ | 0 hits for `organization|tenant`. "Session" = anonymous random token (`X-Trace-Session`), a sandbox, not an identity |
| Employee / driver / vehicle / warehouse / shipment / route management (CRUD) | ❌ | No write endpoint for any entity. Entities exist only as the read-only fixture `backend/app/data/worlds/demo_mini.json` |
| Import (CSV/EDI/API) | ❌ | 0 hits |
| Geographic coordinates | ❌ | `domain/world.py:Location` has id, name, kind, open/close minutes only; distances come from a hand-written `TravelLink` table |
| GPS / telematics / fuel | ❌ | 0 hits |
| External integrations | ❌ | none |
| Persistent operational schedules | ❌ | one immutable world loaded at startup (`api/service.py:SEED_WORLD`) |
| Incident history | 🟠 | runs persist per anonymous session in SQLite (`persistence/db.py`); no cross-session history, no retention policy |
| Recovery approval | 📄 | `POST /runs/{id}/approve` is documented as P1, not registered |
| Modifying real operational state | ❌ | by design: worlds are frozen Pydantic models; plans are never applied |
| Audit logging | ❌ | 0 hits; run events are a per-run trace, not an audit log |
| Notifications | ❌ | 0 hits |
| Driver interface | ❌ | no route; UI routes: `/`, `/guided`, `/incident`, `/workspace` |
| Real-time events | ✅ for run progress only | fetch-SSE + polling (`web/src/api/sse.ts`, `routes_runs.py:_stream`) |
| Production deployment | ❌ | Dockerfile exists; no deployment, Docker image not built in this session |

### Structural limits of the domain model (important for any "real company" direction)

- `World.synthetic: Literal[True]` (`domain/world.py:217`) — the model **rejects** non-synthetic
  data by construction. This is an honesty guard, and it is good, but it shows the current
  model is a scenario format, not an operational data model.
- Time is `Minute` of a single day (0–1440). No dates, timezones, multi-day trips, or
  overnight shifts.
- Capacity is pallets only (no weight/volume), vehicle type is a 2-value enum (reefer/dry),
  no ADR/hazmat, no tachograph / EU 561/2006 driving-time rules (only shift start/end and
  overtime).
- One world per deployment, shared read-only by all sessions.

## 4. What TRACE demonstrates vs what a company could use

TRACE today is a **credible decision-engine prototype**: given a correctly described network
and an incident, it computes consequences and verified alternatives reproducibly and explains
them. A logistics company could not use it on Monday because there is no way to get *their*
network into it (no data model for real schedules, no import, no identity, no persistence of
operational state) and no way for a recommendation to leave the tool (no approval, no
dispatch, no notification).

The gap is not mostly "missing CRUD screens". It is (1) **data ingestion and a real-time
operational model** and (2) **closing the loop** (approve → communicate → observe outcome).

## 5. Documentation contradictions found

| Where | Says | Actually |
|---|---|---|
| `README.md:8–12`, `:117` | "No benchmark results … (none yet)", hybrid "not yet verified" | a real hybrid benchmark is committed (fc2be40) |
| `docs/architecture.md` module map | `GET /api/benchmark/latest` still 501; "Not yet exercised with a real key"; "`bench/results/` empty" | path is `/api/benchmarks/latest`; a key was used for the benchmark; results exist |
| `agents/gemini_adapter.py` docstring | "NOT YET VERIFIED against the live API" | used live in the benchmark |
| `bench/README.md` top | "no benchmark results exist yet" | superseded by its own "Findings" section |
| `README.md:229` | Gemini free-tier quota "not yet verified" | still true: model + run exist, eligibility/quota on the team project not documented |
