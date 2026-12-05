# Architecture

A **modular monolith**: one FastAPI backend and one React frontend in one repository,
deployed as one container. Boundaries are enforced by modules, contracts and ownership,
not by services. See [ADR 0001](adr/0001-modular-monolith-gemini-free-tier.md).

```mermaid
flowchart TD
    UI["React + Vite + TypeScript<br/>(Aya 1: app, UI, API client, decision · Aya 2: graph, timeline, inspector)"]
    API["FastAPI HTTP layer — /api<br/>sessions · world · runs · events · scenarios (Wassim)"]
    ORCH["Recovery orchestrator & agents<br/>state machine · greedy · search · scoring (Soultane)"]
    LLM["LLMPort → Gemini adapter<br/>free tier only · FakeLLM in tests (Soultane)"]
    PORT{{"EnginePort (frozen v1)"}}
    ENG["Deterministic engine<br/>graph · validator · simulator · causal (Wassim)"]
    FAKE["FakeEngine<br/>contract development only"]
    DB[("SQLite<br/>sessions · runs · run events")]
    WORLD[["Immutable JSON world snapshots<br/>isolated scenario forks"]]

    UI -- "same-origin REST + fetch-SSE / polling" --> API
    API --> ORCH
    API --> DB
    ORCH --> LLM
    ORCH --> PORT
    PORT --> ENG
    PORT -. tests only .-> FAKE
    ENG --> WORLD
```

## Module map

| Area | Path | Owner | Status |
|---|---|---|---|
| Domain contracts | `backend/app/domain/` (`world.py`, `incident.py`, `actions.py`, `results.py`, `events.py`) | Wassim (SYS-01); all review | Initial contract, ready for team review |
| Engine | `backend/app/engine/` (`graph.py`, `validator.py`, `simulator.py`, `interventions.py`, `causal.py`) | Wassim (SYS-02…04) | Working: deterministic simulator, dependency graph, validator, causal evidence; `ENGINE` results match the independent golden oracle (6 cases) |
| Engine port | `backend/app/recovery/ports.py` | Shared (Wassim + Soultane) | **Frozen v1** |
| Fake engine | `backend/app/recovery/fake_engine.py` | Soultane | Working, labelled `FAKE_ENGINE` |
| Recovery | `backend/app/recovery/` (`greedy.py`, `search.py`, `scoring.py`, `tools.py`) | Soultane (DEC-01, AI-04) | Working: greedy and bounded search proposals, scoring and ranking, evaluated by the engine |
| Agents | `backend/app/agents/` (`llm_port.py`, `gemini_adapter.py`, `fake_llm.py`, `budget.py`, `intake.py`, `strategist.py`, `orchestrator.py`, `explainer.py`, `prompts/`) | Soultane (AI-01…05) | Working in deterministic mode: intake with clarification, orchestrator, explainer. The LLM (Gemini) path is off by default (`TRACE_LLM_ENABLED=false`); runs then emit `LLM_DEGRADED`. Not yet exercised with a real key here |
| HTTP API | `backend/app/api/` (`routes_*.py`, `schemas.py`, `errors.py`, `deps.py`, `sse.py`) | Wassim (SYS-05) | Implemented on the engine: health, sessions, world, graph, runs, events (JSON polling and fetch-SSE), scenarios. `GET /api/benchmarks/latest` serves the newest valid engine benchmark. Phase 0: interrupted runs are failed at startup, admission is atomic, sessions are rate-limited and expire, the daily LLM budget is persisted |
| Persistence | `backend/app/persistence/` (`db.py`, `repository.py`) | Wassim (SYS-05) | Working: SQLite (sessions, runs, run events, scenarios); path from `TRACE_DB_PATH` |
| Seed data | `backend/app/data/` | Wassim (SYS-01) | Mini fixture, awaiting sign-off |
| App shell, UI kit, API client, state/session | `web/src/app/`, `web/src/ui/`, `web/src/api/`, `web/src/styles/`, `web/src/state/session.ts`, `web/src/mocks/` | Aya 1 (FE-01, FE-02) | Working against the live API (SSE stream, polling fallback) and in mock mode (`VITE_TRACE_DATA_MODE=mock`, labelled `FIXTURE`, dev only) |
| Product screens | `web/src/features/{overview,incident,trace,scenarios,decision}/` | Aya 1 (FE-03…05) | Overview, incident intake + clarification, run trace, Scenario Lab, proof card: working against the live API with `ENGINE` results, and on mock fixtures |
| Graph & replay | `web/src/features/{graph,timeline,inspector,evidence}/`, `web/src/state/workspace.ts` | Aya 2 (VIS-01…04) | Graph, scenario overlay, replay, inspector, evidence: mounted in the workspace, working against the live API (`ENGINE` scenario details) and on fixtures |
| Verification | `docs/golden/`, `backend/tests/golden/`, `web/e2e/` | Aya 2 (QA-01, QA-02) | Golden oracle (hand-calculated): arithmetic tests and the engine comparison pass; e2e preview checks pass, not in CI |
| Benchmark | `bench/` | Soultane (AI-05) | Runner (`bench/run.py`) and one real result (`bench/results/20261204T231419Z.json`), served by `GET /api/benchmarks/latest` |
| Delivery | `Dockerfile`, `Makefile`, `.github/workflows/`, `scripts/`, `app/main.py`, `app/config.py` | Wassim (OPS-01) | Foundation working |

Ownership means technical responsibility, not hierarchy. Cross-module changes are
coordinated (see `CLAUDE.md` and `CONTRIBUTING.md`).

## Run flow (target)

1. `POST /api/sessions` creates an isolated sandbox with the seed world.
2. `POST /api/runs` (structured incident or free text) → `202 {run_id}`.
3. Orchestrator: `INTAKE` (LLM or structured) → `IMPACT` (`EnginePort.impact`) →
   `PROPOSING` (greedy + bounded search first, then optional LLM plans) → `EVALUATING`
   (`EnginePort.evaluate` per plan, on a fork) → optional one `REVISING` → `RANKING`
   (`recovery/scoring.py`) → `COMPLETED`.
4. Every real step appends a `RunEvent`; the UI follows via fetch-based SSE or polling.
5. The UI loads `RunView` and `ScenarioDetail`s; graph, timeline, inspector and Scenario
   Lab all refer to the same `scenario_id`.

Details: [agent-spec.md](agent-spec.md), [api-contracts.md](api-contracts.md).

## Result origins

Every `SimulationResult` and `ScenarioSummary` carries `origin`:

| Value | Produced by | Allowed in demo? |
|---|---|---|
| `ENGINE` | `DeterministicEngine` (production simulator) | Yes — the only source of demo figures |
| `FAKE_ENGINE` | `FakeEngine` (arbitrary stable numbers) | No — tests and contract development only |
| `FIXTURE` | Hand-written contract examples / UI mocks | No — illustrative only; UI shows a MOCK banner |

## Production serving

FastAPI serves `/api/*` and, when `web/dist/index.html` exists (or `TRACE_STATIC_DIR`
is set), the built SPA on the same origin with an `index.html` fallback for client routes.
No CORS configuration is needed. One Uvicorn worker (SQLite + in-process run state). See
[deployment.md](deployment.md).

## Stack

Backend: Python 3.12, uv, FastAPI, Pydantic v2, Uvicorn, NetworkX, stdlib `sqlite3`,
`google-genai`, HTTPX, pytest, Ruff. Frontend: React 19, Vite 8, TypeScript 5.9 (strict),
Tailwind CSS 4, shadcn/ui, React Router, TanStack Query, `@xyflow/react`, dagre, Lucide,
Recharts, Zustand, Vitest, Testing Library, Playwright. Exact versions are in the lockfiles.
