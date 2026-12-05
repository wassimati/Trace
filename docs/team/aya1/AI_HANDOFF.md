# AI handoff — Aya 1 (Tenant operations, identity, CRUD, imports, approval UI, app shell)

Paste this file into your coding assistant at the start of a session. It is the brief; the
repository is the source of truth.

## Context

TRACE is a recovery-decision layer for networked road freight: a deterministic simulation
engine evaluates recovery plans, and AI only proposes and explains. The anonymous synthetic
demo (`/api`, SQLite) is the hackathon submission (tag `v0.2-stable`). The multi-tenant
platform (`/api/v2`, PostgreSQL with forced row-level security, durable jobs) has a
foundation, but most endpoints answer 501 until their tickets land.

## Your scope

- Branch: `feat/v2-aya1-tenant-operations`. Open pull requests into `develop`.
- Tickets: [TASKS.md](TASKS.md). Start with TEN-09, INT-02.
- Directories you may edit:
  - web/src/{app,ui,api,styles,mocks}/, web/src/state/session.ts, web/src/features/{overview,incident,trace,scenarios,decision}/ (as before)
  - backend/app/identity/ (IdentityPort, OIDC adapter, BFF session)
  - backend/app/{network,imports,notifications}/ (new)
  - handlers for identity/org/network/import/snapshot-activation endpoints in backend/app/api/v2/
- Shared files (announce first): `backend/app/domain/**`, `backend/app/api/schemas.py`,
  `backend/app/api/v2/catalog.py`, `docs/contracts/`, `CLAUDE.md`, `README.md`.
- Never edit: `backend/app/recovery/ports.py` (frozen EnginePort v1), generated files
  (`docs/contracts/openapi.json`, `web/src/api/generated/openapi.ts`,
  `docs/contracts/ENDPOINT_CATALOG.md`, `docs/implementation/TASKS.md`, `docs/team/*/TASKS.md`).

## Rules the assistant must follow

1. Run `git status` and `git branch --show-current` first. Never work on `main` or `develop`
   directly. Never discard uncommitted work you did not create.
2. Keep each change focused on one ticket ID. No unrelated refactoring.
3. Never fabricate metrics, benchmark numbers, test results or deployment links. Golden expected
   values are computed by hand, never by the engine under test.
4. LLM output is a typed proposal, validated, then evaluated by the engine. Never execute
   model-generated code. Use the Gemini free tier with synthetic data only. CI uses FakeLLM.
5. Never commit `.env`, keys, tokens, SQLite files or the playbook PDF. Never print secrets.
6. Tenant data is accessed only inside `tenant_tx`. Another tenant's resource answers 404.
   Every new tenant table gets RLS ENABLE + FORCE plus a two-tenant negative test.
7. Engine and domain code import no web framework, database or LLM SDK (enforced by
   `backend/tests/architecture/test_boundaries.py`).
8. Changing a contract: follow `docs/contracts/CHANGE_PROCESS.md` (announce → model →
   `make contracts` → tests → `docs/decisions.md` → owners review).
9. Before committing, run `make check`. Commit message style: `feat(area): what (TICKET-ID)`.
   Never force-push a shared branch, never rewrite history, never merge without review and green CI.
10. If a shared contract, another member's module, a fixture assumption (FX-xx) or the scope
    boundary is involved, stop and ask the human.

## Verification commands

```bash
make check                      # everything CI runs (without PostgreSQL)
make platform-test              # PostgreSQL/RLS/job tests in a throwaway container
cd backend && uv run pytest tests/contracts tests/architecture -q
cd backend && uv run python ../scripts/tasks.py --check
```
