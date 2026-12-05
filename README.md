# TRACE

**See the chain reaction. Stop it before it spreads.**

Agentic disruption intelligence for logistics — built by **The Semicolons** for the
Zyrelyx Global AI Hackathon 2026.

> **Status: integration — development in progress.**
> The deterministic engine, sessions/runs API (JSON polling and fetch-SSE), SQLite run history
> and the recovery orchestrator run end to end without an API key: the UI shows `ENGINE`
> results for the demo incident. Hybrid (Gemini) runs are implemented and were exercised once
> with a team member's free-tier key for the benchmark (`bench/results/20261204T231419Z.json`,
> served by `GET /api/benchmarks/latest`); CI never calls Gemini. On that benchmark,
> deterministic search matched or beat the AI plan in 14 of 14 cases (see `bench/README.md`).
> **Public demo: https://trace-demo-mf8k.onrender.com** (stable release `v0.2-stable`, synthetic
> data, no AI key, verified on 2026-12-05: smoke test and browser walkthrough; see
> [docs/infrastructure/current-state.md](docs/infrastructure/current-state.md)). It runs on a free
> instance that sleeps after 15 idle minutes: the first request can take about a minute. Run
> history is not kept across restarts. No demo video is linked yet.

### Platform foundation (v2, in progress, not part of the demo)

The multi-tenant platform has a tested foundation and **no finished features yet**:
- v2 contracts (`backend/app/domain/v2/`) with an exact v1 adapter;
- PostgreSQL migrations with forced row-level security;
- durable jobs with leases and fencing, and a worker;
- 39 `/api/v2` endpoints in the [catalog](docs/contracts/ENDPOINT_CATALOG.md). Only `/api/v2/health` is implemented; the rest answer `501`.

Start at [docs/architecture/README.md](docs/architecture/README.md), the [ADRs](docs/adr/README.md)
and the [task inventory](docs/implementation/TASKS.md). The independent review that led here is in
[docs/enterprise-review/](docs/enterprise-review/README.md).

---

## The problem

A single failure in a logistics network is never just one failure. A refrigerated truck that
fails its pre-departure check at 08:20 delays its leg; the late arrival misses a cross-dock
connection; a critical cold shipment misses its delivery window. The quick fix (grab the
nearest spare truck) can quietly break a *different* critical delivery later in the day.
Dispatchers have minutes to decide, and they rarely see the second-order effects.

## How TRACE helps

TRACE is a decision-support sandbox for a regional cross-dock carrier. It:

1. receives an operational disruption (structured form or free text),
2. builds the dependency graph between legs, vehicles, drivers and shipments,
3. **simulates** how the disruption cascades over time with a deterministic engine,
4. generates alternative recovery plans (greedy, bounded search and AI proposals),
5. evaluates every plan on an isolated copy of the world with the same engine and objective,
6. recommends the **best evaluated feasible** plan, with the evidence behind it.

| Layer | Responsibility |
|---|---|
| AI (Gemini, free tier) | understands the incident and proposes typed candidate plans |
| Deterministic engine | simulates and validates — the only source of numbers |
| Decision layer | ranks plans transparently and reproducibly |
| Interface | explains: cascade, causal path, scenario comparison, proof card |
| Operator | reviews and decides |

### Signature capabilities (planned)

1. **Temporal cascade replay** — scrub through simulated time and watch a disruption propagate
   along binding constraints, with the causal path for every affected shipment.
2. **Evidence-backed counterfactual recovery** — compare no action, greedy, search and AI plans;
   every metric comes from the engine and links to evidence events.

## Product walkthrough

One path from a disruption to a decision, in four screens:

1. **New incident** — describe the disruption in plain English (or load the demo incident) and
   choose Deterministic or Hybrid planning.
2. **Clarification** — if the text is ambiguous ("the reefer at North"), TRACE asks which of the
   real candidate vehicles is meant; the answer starts a new run.
3. **Workspace · Trace** — the run's actual steps as they happen (live stream, polling as
   fallback): impact computed, plans proposed, each plan validated by the engine. A plan the
   engine rejects stays visible with its exact reason, e.g. an LLM plan that puts cold cargo
   on a dry truck.
4. **Scenario Lab and proof card** — no action, greedy, search and AI plans side by side:
   cost, cost vs no action, on-time and breach counts, actions in plain words. Infeasible plans
   show their reason and no cost. The proof card for the selected plan lists ordered actions,
   evidence ids and assumptions, and calls the winner the best of the plans compared, never
   "optimal".

Every number on screen comes from the API and carries its origin (`ENGINE`, `FAKE_ENGINE`,
`FIXTURE`). The frontend currently runs against labelled fixtures in development mock mode while
the API is built; a production build cannot use mock data. Rehearsal clicks:
[docs/demo-checklist.md](docs/demo-checklist.md).

## Architecture

```mermaid
flowchart LR
  UI["React + Vite + TypeScript<br/>(Aya 1 · Aya 2)"] -- "same-origin REST<br/>+ fetch SSE / polling" --> API["FastAPI<br/>sessions · runs · graph<br/>(Wassim)"]
  API --> ORCH["Recovery orchestrator<br/>state machine · search · ranking<br/>(Soultane)"]
  ORCH -- "LLMPort" --> GEM["Gemini adapter<br/>free tier only"]
  ORCH -- "EnginePort" --> ENG["Deterministic engine<br/>graph · simulation · constraints · causal paths<br/>(Wassim)"]
  API --> DB[("SQLite<br/>sessions · runs · events")]
  ENG --> W["Immutable world snapshots<br/>(synthetic JSON)"]
```

One modular monolith: one FastAPI backend, one React frontend, one Docker image. In production
FastAPI serves the built SPA and the API on the same origin. See
[docs/architecture.md](docs/architecture.md).

## Technology

| Area | Stack (locked versions in `backend/uv.lock`, `web/package-lock.json`) |
|---|---|
| Backend | Python 3.12, uv, FastAPI, Pydantic v2, Uvicorn, NetworkX, SQLite (stdlib), pytest, Ruff |
| AI | Official `google-genai` SDK behind a provider-independent `LLMPort`; deterministic fallback |
| Frontend | React 19, Vite 8, TypeScript 5.9 (strict), Tailwind CSS 4, shadcn/ui, React Router, TanStack Query, React Flow (`@xyflow/react`), dagre, Lucide, Recharts, Zustand |
| Frontend tests | Vitest, Testing Library, Playwright (browser smoke, later) |
| Delivery | Multi-stage Dockerfile, GitHub Actions CI |

## Repository structure

```text
backend/            FastAPI app (uv project)
  app/domain/       shared Pydantic contracts (world, incident, actions, events, results)
  app/engine/       deterministic simulator, dependency graph, causal evidence
  app/recovery/     EnginePort (frozen), FakeEngine (tests only), greedy/search/scoring
  app/agents/       LLMPort, Gemini adapter, intake, strategist, orchestrator
  app/api/          routes, error envelope, HTTP schemas (health implemented)
  app/persistence/  SQLite sessions, runs, events, scenarios
  app/data/         synthetic seed world + reference incident/plans
  tests/            contracts, api, agents, engine, golden
web/                React app (npm project)
  src/app ui api state styles mocks features/{overview,incident,trace,scenarios,decision,
                                              graph,timeline,inspector,evidence}
  e2e/              Playwright smoke
docs/               product, architecture, specs, contracts, team work packages
bench/              benchmark runner and real engine results (bench/results/)
scripts/            OpenAPI/fixture export, smoke check, port check
```

## Getting started

### Prerequisites

| Tool | Version | Install |
|---|---|---|
| Git | any recent | <https://git-scm.com> |
| uv | ≥ 0.11 | <https://docs.astral.sh/uv/getting-started/installation/> (installs Python 3.12 for you) |
| Node.js | 24 LTS (≥ 22.12) | <https://nodejs.org> or a version manager (nvm, fnm, nvm-windows) |
| make | optional | macOS/Linux built in; Windows: use the manual commands below, Git Bash or WSL |
| Docker | optional | only to build/run the production image |

### Install and run

```bash
git clone https://github.com/wassimati/Trace.git
cd Trace
cp .env.example .env          # optional; defaults work without it
make setup                    # uv sync (Python 3.12 + deps) and npm ci
make dev                      # backend http://localhost:8000 + frontend http://localhost:5173
```

Without `make` (any OS):

```bash
cd backend && uv sync && uv run uvicorn app.main:app --reload --port 8000
# second terminal
cd web && npm ci && npm run dev
```

Open <http://localhost:5173>. The foundation page should report **Backend reachable**.
Vite proxies `/api` to `http://localhost:8000`.

### Configuration

The backend reads the **repository-root** `.env` (see [.env.example](.env.example)); real
environment variables override it. Defaults need no API key: `TRACE_LLM_ENABLED=false`.
Never commit `.env`.

### Common commands

| Command | What it does |
|---|---|
| `make setup` | Install locked backend and frontend dependencies |
| `make dev` / `make backend` / `make frontend` | Run both / API only / UI only |
| `make test` | pytest + Vitest |
| `make lint` | Ruff + ESLint + TypeScript |
| `make contracts` | Export OpenAPI → validate & copy fixtures → generate TypeScript types |
| `make check` | Everything CI runs (lint, tests, contract sync, production build) |
| `make smoke` | Check a running instance (`URL=http://localhost:5173` to go through Vite) |
| `make docker-build` / `make docker-run` | Build / run the production image on :8000 |

## Team

Four equal members; ownership means responsibility for a module, not authority over anyone.

| Member | Module | Branch | Work package |
|---|---|---|---|
| Aya 1 | Product interface & frontend integration | `feat/aya1-product-ui` | [docs/team/aya1.md](docs/team/aya1.md) |
| Aya 2 | Graph visualization & verification | `feat/aya2-graph-visualization` | [docs/team/aya2.md](docs/team/aya2.md) |
| Soultane | AI agents & decision engine | `feat/soultane-ai-agents` | [docs/team/soultane.md](docs/team/soultane.md) |
| Wassim | Backend & systems | `feat/wassim-core-backend` | [docs/team/wassim.md](docs/team/wassim.md) |

Everyone takes part in integration, testing, architecture decisions and the final presentation.
Workflow: [CONTRIBUTING.md](CONTRIBUTING.md). Rules for AI coding assistants: [CLAUDE.md](CLAUDE.md).

## Documentation

| Document | Content |
|---|---|
| [docs/README.md](docs/README.md) | Documentation index |
| [docs/product.md](docs/product.md) | Problem, user, scope (P0 / P1 / cut) |
| [docs/architecture.md](docs/architecture.md) | System design, modules, ownership |
| [docs/engine-spec.md](docs/engine-spec.md) | Simulation rules, actions, fixture timeline |
| [docs/agent-spec.md](docs/agent-spec.md) | AI roles, tools, state machine, quota policy |
| [docs/api-contracts.md](docs/api-contracts.md) | Endpoints, payloads, errors, events |
| [docs/ui.md](docs/ui.md) | Sage & Graphite design system and UX journey |
| [docs/testing.md](docs/testing.md) · [docs/execution.md](docs/execution.md) | Test gates · sprint plan |
| [docs/deployment.md](docs/deployment.md) · [docs/risks.md](docs/risks.md) · [docs/demo.md](docs/demo.md) | Delivery · risks · demo storyboard |
| [docs/decisions.md](docs/decisions.md) | Decision log and open fixture assumptions |

## AI runtime: Gemini free tier only

TRACE's runtime AI uses an eligible **Gemini free-tier** model through the official
`google-genai` SDK. Billing is never enabled. The model id is chosen only after a provider
spike verifies availability, structured output, function calling and the project's actual
quota. Calls are capped per run and per day; on quota errors, timeouts or a missing key, TRACE
switches to an explicitly labelled deterministic mode instead of faking AI output. The app, its
tests and CI run fully without an API key.

## Disclosures

- **Synthetic data.** Every vehicle, driver, shipment, location, time and cost is synthetic.
  No customer, health or personal data is used.
- **AI-assisted development.** The team uses AI coding assistants (including Claude Code) during
  development; this foundation was scaffolded with Claude Code under the team's direction.
  Assistants follow [CLAUDE.md](CLAUDE.md). All third-party libraries are credited through their
  package manifests.
- **Claims.** Results will be described as "verified under the modeled constraints and
  assumptions". TRACE makes no claim of real-world prediction accuracy or global optimality.

## Current limitations

- One synthetic world (the corrected mini fixture); one incident type (pre-departure vehicle
  breakdown). Several fixture details are assumptions awaiting sign-off (see below).
- Shared contracts and the seed fixture are drafts awaiting team review; several fixture
  details are documented assumptions (FX-01…FX-12 in [docs/decisions.md](docs/decisions.md)).
- Contract examples and UI mocks are illustrative (`origin: "FIXTURE"`), not measured results.
- Gemini free-tier output is used for synthetic data only; free-tier terms do not allow
  real customer data (see docs/enterprise-review/08-ai-architecture.md).
- The public demo runs on a free Render instance (sleeps when idle, ephemeral run history); the v2 platform is not deployed.

## License

Pending a team decision. Until a license is added, all rights are reserved by the authors.
