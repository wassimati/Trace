# CLAUDE.md — rules for AI coding assistants working on TRACE

TRACE is built by four equal contributors (Aya 1, Aya 2, Soultane, Wassim). Each owns a
module; nobody owns the project. These rules apply to Claude Code and any other assistant.

## 1. Before you change anything

1. Run `git status` and `git branch --show-current`. Do not work on `main` directly.
   Never discard uncommitted work you did not create.
2. Read, in this order:
   - `docs/team/<member>.md` — the work package of the person you are helping
   - `docs/architecture.md` and `docs/api-contracts.md`
   - the spec for your area: `docs/engine-spec.md`, `docs/agent-spec.md` or `docs/ui.md`
   - `docs/decisions.md` (adopted decisions and open fixture assumptions)
3. Confirm which ticket you are implementing. Keep the change focused on that ticket.

## 2. Ownership (module responsibility, not hierarchy)

| Member | Owns |
|---|---|
| Aya 1 | `web/src/{app,ui,api,styles,mocks}/`, `web/src/state/session.ts`, `web/src/features/{overview,incident,trace,scenarios,decision}/` |
| Aya 2 | `web/src/features/{graph,timeline,inspector,evidence}/`, `web/src/state/workspace.ts`, `web/e2e/`, `docs/golden/`, `backend/tests/golden/` |
| Soultane | `backend/app/agents/`, `backend/app/recovery/` (except the frozen `ports.py`), `backend/tests/agents/`, `bench/` |
| Wassim | `backend/app/{domain,engine,api,persistence,data}/`, `backend/app/{main,config}.py`, `backend/tests/{engine,api}/`, `scripts/`, `Dockerfile`, `Makefile`, `.github/workflows/` |

v2 additions (foundation, 2026-12-05):

| Member | Also owns |
|---|---|
| Aya 1 | `backend/app/identity/`, `backend/app/{network,imports,notifications}/` (new), v2 handlers for identity/org/network/import/snapshot-activation endpoints |
| Aya 2 | `backend/app/resilience/`, `backend/tests/resilience/` (new), `backend/tests/contracts/golden_v2/` (verification), `ops/observability/grafana/dashboards/` |
| Soultane | v2 handlers for AI and explanation endpoints |
| Wassim | `backend/app/{platform,jobs}/`, `backend/migrations/`, `backend/app/api/v2/{catalog,routes,schemas}.py`, `backend/tests/{platform,architecture,contracts,integrations}/`, `backend/app/integrations/` (PLT-09), `ops/`, `compose.yaml` |

`backend/app/domain/v2/` and `backend/app/api/v2/catalog.py` are **shared contracts**. Your
work package and tasks are in `docs/team/<member>/` (README, TASKS, AI_HANDOFF).

- Do not edit another member's directories without their agreement. If you must, say so
  explicitly in the PR and ask that member to review.
- No unrelated refactoring, renaming or reformatting outside the ticket.

## 3. Shared contracts

Schema source of truth: Pydantic models in `backend/app/domain/` (v2: `backend/app/domain/v2/`),
`backend/app/api/schemas.py` and the v2 endpoint catalog `backend/app/api/v2/catalog.py`.
`backend/app/recovery/ports.py` (EnginePort) is **frozen v1**. Frozen v2 contract IDs and the
sign-off status: `docs/contracts/FREEZE.md`. Process: `docs/contracts/CHANGE_PROCESS.md`.

To change a contract: announce it to the team first → edit the Pydantic model → `make contracts`
→ commit `docs/contracts/openapi.json`, `web/src/mocks/fixtures/`,
`web/src/api/generated/openapi.ts` and `docs/contracts/ENDPOINT_CATALOG.md` → record it in
`docs/decisions.md`.
Never hand-edit generated files. Never invent a second field name for an existing concept.

## 4. Honesty rules (non-negotiable)

- Never fabricate simulation metrics, benchmark numbers, test results or deployment links.
- Every result carries `origin`: `ENGINE`, `FAKE_ENGINE` or `FIXTURE`. Only `ENGINE` results
  may appear in the demo, README figures, benchmark or golden files. Label everything else.
- Never generate golden expected values with the engine they are meant to test.
- Never mark an endpoint, agent or engine as working before it is. Planned endpoints return
  `501 NOT_IMPLEMENTED` until implemented.
- LLM output is a proposal: it must be a typed `RecoveryPlan`/incident, validated, and evaluated
  by the deterministic engine. No model-generated code is ever executed.

## 5. AI runtime and secrets

- Runtime AI = Gemini **free tier only** via `google-genai`. Never enable billing, never add a paid
  provider, never rotate keys/projects to evade quota. Claude is a development assistant, not runtime.
- Keep calls bounded (`TRACE_MAX_LLM_CALLS`, daily cap, timeouts, no unbounded retries).
  Tests and CI use FakeLLM / deterministic mode and must never need a key.
- Never commit `.env`, keys, tokens, SQLite files or `TRACE_Team_Playbook.pdf`. Never print secrets.
- Use synthetic data only.

## 6. Commands

```bash
make setup            # uv sync + npm ci
make dev              # backend :8000 + frontend :5173 (Ctrl+C stops both)
make backend          # cd backend && uv run uvicorn app.main:app --reload --port 8000
make frontend         # cd web && npm run dev
make test             # pytest + vitest
make lint             # ruff check/format --check + eslint + tsc
make contracts        # OpenAPI -> fixtures -> TS types
make check            # everything CI runs: lint, test, contracts-check, build
make smoke            # against a running backend (URL=http://localhost:5173 to go via Vite)
make tasks            # check the task DAG and regenerate TASKS.md views
make platform-test    # PostgreSQL/RLS/job tests in a throwaway container (Docker)
make platform-up      # compose profile "platform": PostgreSQL + migrations + workers
```

Platform rules (v2): tenant data only inside `tenant_tx` (RLS context is transaction-local);
every new tenant table gets `ENABLE` + `FORCE ROW LEVEL SECURITY` and a two-tenant negative
test; the app role is never the owner and never `BYPASSRLS`; migrations run as the migration
role. Unimplemented v2 behaviour answers `501` with ticket and owner.

Single tests: `cd backend && uv run pytest tests/engine -k transfer` ·
`cd web && npx vitest run src/features/graph`.

## 7. Git

- Run the relevant tests (ideally `make check`) before every commit.
- Small, focused commits: `feat(engine): transfer cutoff check (SYS-03)`.
- `main` = verified releases only; `develop` = integration. Push your branch
  (`feat/v2-<member>-...`); open a PR into `develop` using the template; review by the named
  reviewer and green CI before merge. Releases: `develop` → `main` by reviewed PR after the gate.
- Never `git push --force` to shared branches, never `git reset --hard` or `git clean -fd`
  someone else's work, never rewrite `main` history.

## 8. When unsure

Stop and ask the human when a shared contract, another member's module, a fixture assumption
(FX-xx in `docs/decisions.md`) or the P0/P1 scope boundary is involved.
