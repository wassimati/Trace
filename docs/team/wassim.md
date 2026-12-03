# Wassim — Backend & Systems

> TRACE receives an operational disruption (P0: a pre-departure truck breakdown), computes the
> cascading consequences over the day with a deterministic simulator, evaluates alternative
> recovery plans on isolated copies of the world, and recommends the best evaluated feasible
> plan with verifiable evidence. The deterministic engine is the critical dependency: *the AI
> proposes, the engine simulates and validates.*

**Role:** you own the domain contracts, the deterministic simulation core, the HTTP API,
persistence and delivery (Docker, CI). One of four equal contributors — module
responsibility, not authority. Do not absorb other members' unfinished modules; cut optional
complexity first.

**Branch:** `feat/wassim-core-backend`

## Owned directories / files

```text
backend/app/domain/        backend/app/main.py        backend/tests/engine/
backend/app/engine/        backend/app/config.py      backend/tests/api/
backend/app/api/           scripts/                   Dockerfile
backend/app/persistence/   Makefile                   .github/workflows/
backend/app/data/
```
Shared with everyone (announce changes): `backend/app/domain/*`, `backend/app/api/schemas.py`,
`backend/app/recovery/ports.py`, `docs/contracts/`.

## Implement / do not implement

| Implement | Do NOT implement |
|---|---|
| Domain models, world validation, fixture | Greedy/search/ranking, agents, Gemini (Soultane) |
| NetworkX dependency graph, static/dynamic validation | Frontend screens (Aya 1, Aya 2) |
| Temporal simulator + typed interventions | Golden expected values (Aya 2, independently) |
| Causal evidence, graph overlays | Dock queues, automatic rebooking, in-transit failure (cut) |
| Sessions, runs, SSE/polling, SQLite, errors | PostgreSQL, Redis, Celery, microservices |
| Docker, CI, env, SPA serving, smoke | Paid hosting decisions alone (team decision) |

## Technologies

Python 3.12 · uv · FastAPI · Pydantic v2 · NetworkX · stdlib `sqlite3` · Uvicorn (1 worker) ·
pytest · Ruff · Docker multi-stage · GitHub Actions.

## Current foundation (what already exists)

* **SYS-01 is largely delivered as a DRAFT:** `backend/app/domain/{world,incident,actions,events,results}.py`, `backend/app/api/schemas.py`, `backend/app/recovery/ports.py` (EnginePort v1), fixture `backend/app/data/worlds/demo_mini.json` and scenario inputs `backend/app/data/scenarios/*.json`, contract examples and OpenAPI. All awaiting team review.
* `GET /api/health` works. All other routes are registered with typed schemas and return `501 NOT_IMPLEMENTED` (`backend/app/api/routes_*.py`).
* `DeterministicEngine` in `backend/app/engine/simulator.py` raises `NotImplementedError`; `graph.py`, `validator.py`, `interventions.py`, `causal.py`, `persistence/*`, `api/sse.py` are documented stubs.
* Dockerfile, Makefile, CI and `scripts/{export_openapi,export_fixtures,smoke,check_ports}.py` exist.

## Shared contracts you produce

| Consumer | Contract |
|---|---|
| Soultane | `EnginePort` (`impact`, `evaluate`, `options_for_leg`, `alternatives`), `SimulationResult`, `VehicleOption`, `LegOption`, `ConstraintViolation` |
| Aya 1 | `/api/*` routes, `RunView`, `RunEvent`, error envelope, `X-Trace-Session`, OpenAPI → `web/src/api/generated/openapi.ts` |
| Aya 2 | `WorldGraph`, `ScenarioDetail` (`node_overlay`, `edge_overlay`, `added_nodes`, `added_edges`), `SimulationEvent`, `LegTiming`, `CausalPath` |
| Everyone | `docs/contracts/openapi.json`, `docs/contracts/examples/*.json` (validated via `manifest.json`) |

After any schema change: `make contracts`, commit the regenerated files, announce it.

## Dependencies on other members

* **Aya 2:** independent golden oracle `docs/golden/demo_expected.json` (QA-01). SYS-03 is not "correct" until it matches. Never tune the engine just to hit a preferred number; disagreements go to `docs/decisions.md`.
* **Soultane:** orchestrator (AI-05) called by `POST /api/runs`; ranking/recommendation. Until then runs can be wired deterministically. Pair on engine integration (4 Dec).
* **Aya 1:** consumes the API; tell her when endpoints move from 501 to implemented.
* **All:** sign-off on fixture assumptions FX-01…FX-12.

## Mock data
* Fixture world + scenario inputs in `backend/app/data/`.
* `FakeEngine` (`backend/app/recovery/fake_engine.py`) lets others work before your engine exists — never wire it as the production engine.
* Examples in `docs/contracts/examples/` have `origin: "FIXTURE"`; real results must use `origin: "ENGINE"`.

## Run your subsystem

```bash
make setup
make backend                          # FastAPI on :8000 with reload
make dev                              # backend + frontend
make test-backend                     # pytest
make lint
make contracts                        # OpenAPI -> fixtures -> TS types
make check                            # everything CI runs
make smoke                            # against a running backend (URL=... to override)
make docker-build && make docker-run  # production image on :8000
# Manual:
cd backend && uv sync
cd backend && uv run uvicorn app.main:app --reload --port 8000
cd backend && uv run pytest && uv run ruff check . && uv run ruff format --check .
cd backend && uv run python ../scripts/export_openapi.py
```

## Tickets (19 h implementation + 5 h integration/QA/demo ≈ 24 h)

### SYS-01 — Domain contracts & seed world (3 h; mostly done as draft)
* **Remaining:** walk the team through the contracts; collect review; decide FX-01…FX-12 in `docs/decisions.md` (driver IDs, pallets, L-25 destination, clinic km, L-30 other cargo, turnaround after deadhead, cost_per_km vs cost model…); freeze.
* **Acceptance:** validated baseline world and sample JSON shared with all; decisions recorded.
* **Tests:** `uv run pytest tests/contracts`.

### SYS-02 — Dependency graph & static validation (3 h)
* **Files:** `engine/graph.py`, `engine/validator.py`, `tests/engine/`.
* **Acceptance:** NetworkX DiGraph with a list of `DependencyConstraint` per (source, target) — parallel vehicle/driver/transfer constraints preserved; cycle detection; vehicle eligibility (reefer), capacity, driver/resource consistency, route continuity; `WorldGraph` payload builder.
* **Tests:** parallel constraints, cycles, dry truck for cold cargo, capacity overflow.
* **Fallback:** skip `WorldGraph` context edges; dependency edges only.

### SYS-03 — Temporal simulator & recovery actions (5 h)
* **Files:** `engine/simulator.py`, `engine/interventions.py`.
* **Acceptance:** integer minutes; resource sequences scheduled topologically; loading start ≥ max(planned_dep − load_min, vehicle availability, previous vehicle end + turnaround, previous driver end + gap, reposition arrival); explicit DEADHEAD repositioning; loading/unloading; transfer readiness checked against the outbound **loading start**; HOLD changes earliest departure (bounded); missed connection → shipment UNFULFILLED (no rebooking); availability windows and shifts; every scenario on an isolated fork; deterministic `state_hash`; hard violations returned, service lateness as penalty.
* **Tests:** delay absorbed by slack; missed transfer at exact cutoff; snapshot isolation (base world unchanged); same input → same hash; golden oracle once Aya 2's file exists.
* **Fallback:** mini fixture only; REASSIGN + TRANSFER + HOLD without multi-leg reassignments.

### SYS-04 — Causal evidence (2 h)
* **Files:** `engine/causal.py`, result payload.
* **Acceptance:** `SimulationEvent`s with stable ids and `cause_event_id`; binding constraint, planned vs actual, slack consumed per delayed/missed operation; `CausalPath`s; node/edge overlays and scenario-only `added_*` structure; evidence ids resolve; baseline vs compound differ correctly.
* **Tests:** every `evidence_id` resolves; SH-21 path in no-action.
* **Fallback:** events + cause ids only; overlays later.

### SYS-05 — API & persistence (3 h)
* **Files:** `api/routes_*.py`, `api/sse.py`, `persistence/db.py`, `persistence/repository.py`, `tests/api/`.
* **Acceptance:** sessions with random tokens; ownership check on every run/event/scenario/reset; run lifecycle; SQLite (sessions, runs, ordered events, scenarios); graph and scenario endpoints; fetch-SSE with `Last-Event-ID` replay **and** JSON polling (`after_seq`); typed errors, no stack traces; works without an API key. Remove each endpoint's row from `tests/api/test_planned_endpoints.py` as it becomes real.
* **Tests:** cross-session access → 404; event order/dedup; reset isolation.
* **Fallback:** polling only.

### OPS-01 — DevOps & delivery (3 h)
* **Files:** `Dockerfile`, `Makefile`, `.github/workflows/ci.yml`, `.env.example`, `scripts/smoke.py`, `main.py` (SPA serving).
* **Acceptance:** one container serving SPA + API on one origin, single worker, SQLite path documented; CI green; smoke covers health + a deterministic incident run; deployed URL verified on a legitimately free host (or a team decision on cost).
* **Fallback:** recorded demo against local Docker if hosting fails.

## Required tests before each PR
`make check` (and `make docker-build` when touching Dockerfile/serving).

## Commit & PR
```bash
git switch feat/wassim-core-backend && git pull
git add backend/app/engine backend/tests/engine && git commit -m "feat(sys-02): dependency graph with parallel constraints"
make check && git push
# PR into main with .github/pull_request_template.md; schema changes: announce + make contracts
```

## Integration
Your engine is called by Soultane's recovery layer through EnginePort; your API serves Aya 1's
screens and Aya 2's graph/replay; your Docker image is the public demo. Correctness first:
the golden oracle must pass before figures appear anywhere.

## Coding-assistant kickoff prompt

```text
You are helping Wassim (Backend & Systems) on TRACE.
1. Read CLAUDE.md, docs/team/wassim.md, docs/architecture.md, docs/api-contracts.md,
   docs/engine-spec.md and docs/decisions.md.
2. Run `git status` and confirm the branch is feat/wassim-core-backend (or cut from it).
3. Inspect backend/app/domain, engine, api, persistence, data and backend/tests first.
4. Implement ONLY Wassim's tickets, in order: SYS-01 (review/decisions), SYS-02, SYS-03,
   SYS-04, SYS-05, OPS-01. Do not edit agents/recovery (except with Soultane's agreement),
   frontend code, docs/golden or backend/tests/golden.
5. The engine must be deterministic, integer-minute, snapshot-isolated, and must return hard
   violations instead of raising. Never generate golden expected values from the engine.
6. Never fabricate metrics; never wire FakeEngine as production; never present FIXTURE or
   FAKE_ENGINE results as real.
7. Run `make check` before every commit; run `make contracts` after any schema change.
8. If a shared contract (domain models, API schemas, EnginePort) must change, stop and ask me first.
