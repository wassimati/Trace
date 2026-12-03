# The Semicolons — team map

TRACE is built by four **equal** contributors. Each person is responsible for a module and
its tests; nobody has authority over anyone else's work. Integration, testing, architecture
decisions and the final presentation are shared by all four.

| Member | Module responsibility | Branch | Owned directories (summary) | First ticket |
|---|---|---|---|---|
| Aya 1 | Product interface & frontend integration | `feat/aya1-product-ui` | `web/src/{app,ui,api,styles,mocks}`, `web/src/state/session.ts`, `web/src/features/{overview,incident,trace,scenarios,decision}` | FE-01 |
| Aya 2 | Graph visualization & verification | `feat/aya2-graph-visualization` | `web/src/features/{graph,timeline,inspector,evidence}`, `web/src/state/workspace.ts`, `web/e2e/`, `docs/golden/`, `backend/tests/golden/` | QA-01 (oracle) + VIS-01 |
| Soultane | AI agents & decision engine | `feat/soultane-ai-agents` | `backend/app/agents/`, `backend/app/recovery/`, `backend/tests/agents/`, `bench/` | AI-01 (Gemini spike) |
| Wassim | Backend & systems | `feat/wassim-core-backend` | `backend/app/{domain,engine,api,persistence,data}`, `main.py`, `config.py`, `backend/tests/{engine,api}`, `scripts/`, `Dockerfile`, `Makefile`, `.github/workflows/` | SYS-01 review → SYS-02 |

Shared by everyone (announce before changing): `backend/app/recovery/ports.py` (EnginePort),
`backend/app/domain/*`, `backend/app/api/schemas.py`, `docs/contracts/`, `CLAUDE.md`, `README.md`, `docs/`.

Individual guides: [aya1.md](aya1.md) · [aya2.md](aya2.md) · [soultane.md](soultane.md) · [wassim.md](wassim.md)

## Current status (foundation)

* Only `GET /api/health` is implemented. Every other endpoint returns `501 NOT_IMPLEMENTED`.
* Domain contracts, the mini fixture and the EnginePort exist as a **draft for team review**.
* `DeterministicEngine` raises `NotImplementedError`; agent modules are stubs; `FakeEngine` exists for contract work only.
* No measured simulation or benchmark numbers exist yet.

## Collaboration rules

1. `main` is the integration branch. Work on your team branch (or short `feat/<ticket>-name` branches cut from it) and open PRs into `main`.
2. Peer review when practical — any member can review any PR. CI must be green before merge.
3. Merge to `main` at least twice a day; rebase/merge `main` into your branch often.
4. Shared-contract changes (domain models, API schemas, EnginePort, examples) are **announced in the team chat first**, recorded in `docs/decisions.md`, followed by `make contracts`.
5. No edits in another member's directories without agreeing first. Small fixes: ask, or open a PR and tag them.
6. Never commit secrets, never enable paid AI, never present FIXTURE / FAKE_ENGINE values as real results.
7. Run `make check` before pushing.

## Reporting blockers

1. Post in the team chat: what is blocked, which ticket, what you need, from whom.
2. Open a GitHub issue with the **Task** or **Bug** template and add the label `blocked`.
3. While waiting, continue with mocks (`FakeEngine`, `VITE_TRACE_DATA_MODE=mock`) or the next independent ticket.

## Checkpoints (Morocco time, playbook p.23)

| When | Shared deliverable |
|---|---|
| 3 Dec afternoon | Scope approved, repo created, domain/API/EnginePort frozen, fixture seeded, tokens, Gemini quota spike |
| 3 Dec evening | FastAPI/Vite skeleton running; CI + deployment path tested; golden oracle ready; agent and UI mocks |
| 4 Dec 18:00 | Engine + validation green; UI flow and graph on fixtures; search and intake contract tests |
| 4 Dec 22:00 | Deterministic live end-to-end. If it fails: cut all P1, polling + event timeline UI |
| 5 Dec 13:00 | Hybrid run deployed with deterministic fallback; small benchmark started; causal inspector validated |
| 5 Dec 23:00 | Feature freeze. Record a real replay if possible; test public URL and fallback |
| 6 Dec 09:00–17:30 | Critical fixes, rehearsal, real demo capture, README and submission links |
| **6 Dec 20:00** | **Internal submission.** All four registered; verify in incognito; tag `v1.0` |

Official deadline: 7 Dec 06:00 Morocco time. Capacity assumption: ~24 focused hours per member (19 implementation + 5 integration/QA/demo), adjusted to real availability.
