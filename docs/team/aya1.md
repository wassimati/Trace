# Aya 1 — Product Interface & Frontend Integration

> TRACE receives an operational disruption (P0: a pre-departure truck breakdown), computes the
> cascading consequences over the day with a deterministic simulator, evaluates alternative
> recovery plans on isolated copies of the world, and recommends the best evaluated feasible
> plan with verifiable evidence. *The AI proposes, the engine simulates and validates, the
> decision layer ranks, the interface explains, the operator reviews.*

**Role:** you own the user journey, the design system and the frontend's connection to the API.
You are one of four equal contributors; ownership means responsibility for these modules and
their tests, not authority over anyone.

**Branch:** `feat/aya1-product-ui`

## Owned directories

```text
web/src/app/              web/src/features/overview/
web/src/ui/               web/src/features/incident/
web/src/api/              web/src/features/trace/
web/src/styles/           web/src/features/scenarios/
web/src/state/session.ts  web/src/features/decision/
web/src/mocks/            (fixtures/ inside it is GENERATED — see below)
```

## Implement / do not implement

| Implement | Do NOT implement |
|---|---|
| App shell, routes, navigation, tokens, shared components | Graph, timeline, inspector, evidence (Aya 2) |
| Typed API client, session header, SSE/polling, mock mode | Simulation logic or metrics calculation (Wassim) |
| Overview, incident form + free text + clarification | Ranking, plan generation, LLM calls (Soultane) |
| Run trace panel, Scenario Lab, proof card | Any number not returned by the API |
| Frontend QA, README product pitch | P1 approval UI before P0 passes |

## Technologies

React 19 · Vite 8 · TypeScript 5.9 strict (pinned for typescript-eslint) · Tailwind CSS 4 ·
shadcn/ui (`components.json`, primitives in `web/src/ui/primitives/`, Button already added;
add more with `npx shadcn@4.24.0 add <name>`) · React Router 8 · TanStack Query 5 · Zustand
(shared state only) · Lucide · Recharts (optional) · Vitest + Testing Library.

## Shared contracts you consume

| What | Where |
|---|---|
| Pydantic source of truth | `backend/app/api/schemas.py` (`HealthResponse`, `SessionCreated`, `CreateRunRequest`, `RunAccepted`, `RunView`, `LlmUsage`), `backend/app/domain/results.py` (`ScenarioSummary`, `ScenarioDetail`, `Recommendation`, `ScenarioMetrics`, `ResultOrigin`), `backend/app/domain/events.py` (`RunEvent`, `RunStatus`, `RunEventType`), `backend/app/domain/incident.py` (`VehicleBreakdownIncident`, `ClarificationRequest`) |
| OpenAPI | `docs/contracts/openapi.json` |
| Generated TS types | `web/src/api/generated/openapi.ts` (never hand-edit) |
| Friendly aliases | `web/src/api/types.ts` |
| Example payloads | `docs/contracts/examples/*.json` → copied to `web/src/mocks/fixtures/` by `make contracts` |
| Design tokens | `web/src/styles/tokens.css`, `web/src/styles/index.css`, `docs/ui.md` |

Key API facts: session token from `POST /api/sessions`, sent as header `X-Trace-Session` on
every call. Native `EventSource` cannot send that header → use **fetch-based SSE** or polling
`GET /api/runs/{id}/events?after_seq=N`. Deduplicate events on `(run_id, seq)`. Errors are
`{"error": {"code", "message", "details"}}`. Today every endpoint except `/api/health`
returns `501 NOT_IMPLEMENTED` — build against fixtures.

## Dependencies on other members

* **Wassim:** API implementation (SYS-05) and schema changes; you coordinate TS type regeneration with him. Until then: fixtures.
* **Aya 2:** shared workspace state (`web/src/state/workspace.ts`: active scenario id, selected node, time cursor). Agree the shape before FE-05. Your Scenario Lab selection must drive her graph overlay.
* **Soultane:** event types and summaries in the trace panel; `llm_degraded` semantics; clarification payloads.

## Mock data

* `echo "VITE_TRACE_DATA_MODE=mock" > web/.env.local` then `make frontend`.
* Fixtures carry `origin: "FIXTURE"` — illustrative values from the playbook's hand calculations, **not** engine output. Mock mode must show the MOCK banner and is excluded from the submitted demo.
* Production UI must display `origin` honestly (`ENGINE` / `FAKE_ENGINE` / `FIXTURE`).

## Run your subsystem

```bash
make setup        # uv sync + npm ci
make dev          # backend :8000 + frontend :5173 (Vite proxies /api)
make frontend     # frontend only
make test         # pytest + vitest
make lint         # ruff + eslint + tsc
make contracts    # after any backend schema change: OpenAPI -> fixtures -> TS types
make check        # everything CI runs
# Manual (Windows without make):
cd web && npm ci && npm run dev
cd web && npm run lint && npm run typecheck && npm test && npm run build
```

## Tickets (19 h implementation + 5 h integration/QA/demo ≈ 24 h)

### FE-01 — App shell & design system (3 h)
* **Depends on:** nothing.
* **Files:** `web/src/app/*` (router, AppShell, routes), `web/src/ui/*`, `web/src/styles/*`.
* **Acceptance:** routing + main navigation; Sage & Graphite tokens applied; typography (Inter/Geist, mono for IDs/times); buttons, tables, status labels (icon + text, never colour alone); loading / empty / error components; visible keyboard focus.
* **Tests:** component tests for status label and error state; `npm test`, `npm run lint`.
* **Fallback:** one workspace route; plain tables.

### FE-02 — API client & mock mode (3 h)
* **Depends on:** OpenAPI (exists); session strategy (docs/api-contracts.md).
* **Files:** `web/src/api/client.ts`, `web/src/api/types.ts`, `web/src/api/mode.ts`, `web/src/state/session.ts`, `web/src/mocks/*`.
* **Acceptance:** typed client for every contract route; `X-Trace-Session` handling; fetch-SSE or polling; event dedup; same code path works with fixtures and the real API; `ApiRequestError` surfaces `code`.
* **Tests:** dedup, error envelope parsing, mock-mode switch.
* **Fallback:** polling only.
* **Status:** done with polling (`getEvents(runId, afterSeq)` + `mergeEvents`); SSE split into FE-02b.

### FE-02b — Fetch-based SSE for run events (follow-up)
* Fetch-based SSE for run events (`Accept: text/event-stream`, `Last-Event-ID` reconnect); polling stays as fallback.
* **Status:** done in mock mode / unit tests (`streamEvents` in `web/src/api/client.ts`, parser `web/src/api/sse.ts`, transport in `useRunTrace`). Not yet tried against a real stream: the endpoint still answers 501, so the client falls back to polling.

### FE-03 — Overview & incident input (4 h)
* **Depends on:** FE-01, FE-02; `World`, `CreateRunRequest`, `ClarificationRequest`.
* **Files:** `web/src/features/overview/*`, `web/src/features/incident/*`.
* **Acceptance:** world summary; structured form (vehicle select, time, repair minutes) and free-text input; client validation; clarification flow (`RunView.status = NEEDS_CLARIFICATION`); creates and opens a real run once the API exists.
* **Tests:** form validation, clarification rendering, submit payload shape.
* **Fallback:** structured form only.
* **Status:** free text and clarification flow done (mock mode); world summary and structured form not started (`GET /api/world` is 501 and has no world-summary fixture).

### FE-04 — Agent execution trace (3 h)
* **Depends on:** FE-02; `RunEvent` contract.
* **Files:** `web/src/features/trace/*`.
* **Acceptance:** renders actual `RunEvent`s only (stage, plan/tool summaries, `PLAN_REJECTED`, `LLM_DEGRADED`, `RUN_FAILED`); no invented progress; retry/polling works.
* **Tests:** renders `run_events.json` fixture; degraded and failed states.
* **Fallback:** simple ordered list.

### FE-05 — Scenario Lab & proof card (4 h)
* **Depends on:** FE-02; Aya 2's workspace store; `ScenarioSummary`, `ScenarioDetail`, `Recommendation`.
* **Files:** `web/src/features/scenarios/*`, `web/src/features/decision/*`.
* **Acceptance:** no-action / greedy / search / LLM rows; metrics comparison; infeasible (hard violation) vs inferior (worse objective) clearly distinguished with exact reasons; selecting a scenario updates the graph via the shared scenario id; proof card shows ordered actions, evidence ids, assumptions; never "globally optimal"; all numbers from the API.
* **Tests:** infeasible row rendering, selection sync, proof card with `scenario_detail_compound.json`.
* **Fallback:** table comparison + text proof card.

### FE-06 — Frontend QA & product documentation (2 h)
* **Acceptance:** interaction tests, error states, accessibility pass (labels, focus, contrast), production build, no mock data in production, README product section, demo prep with the team.
* **Tests:** `make check`.
* **Status:** interaction tests (`web/src/app/flow.test.tsx`), contrast guard, skip link, page titles, production build forced to API mode (no mock chunk in `dist/`), README product section, [demo checklist](../demo-checklist.md). `make check` not run locally (frontend checks only).

## Required tests before each PR
`cd web && npm run lint && npm run typecheck && npm test && npm run build` (or `make check`).

## Commit & PR
```bash
git switch feat/aya1-product-ui && git pull
# small, focused commits
git add <your files> && git commit -m "feat(fe-03): incident form with clarification"
make check && git push
# open a PR into main using .github/pull_request_template.md; ask a teammate to review
```

## Integration
Your screens are the product judges see: Overview → Incident → Workspace (trace + Aya 2's
graph/timeline/inspector) → Scenario Lab → Proof card. Everything displayed comes from the
API produced by Wassim's engine and Soultane's orchestrator.

## Coding-assistant kickoff prompt

```text
You are helping Aya 1 (Product Interface & Frontend Integration) on TRACE.
1. Read CLAUDE.md, docs/team/aya1.md, docs/architecture.md, docs/api-contracts.md and docs/ui.md.
2. Run `git status` and confirm the branch is feat/aya1-product-ui (or a branch cut from it).
3. Inspect web/ and docs/contracts/ before changing anything.
4. Implement ONLY Aya 1's tickets, in order: FE-01, FE-02, FE-03, FE-04, FE-05, FE-06.
   Work only in Aya 1's directories. Do not edit graph/timeline/inspector/evidence,
   workspace.ts, or any backend code without explicit coordination.
5. Never fabricate metrics. Treat FIXTURE and FAKE_ENGINE results as illustrative and label
   them; never present them as engine results. Never hand-edit web/src/api/generated/.
6. Run `make check` before every commit. Keep commits small and focused.
7. If a shared contract (API schema, types, fixtures) must change, stop and ask me first.
