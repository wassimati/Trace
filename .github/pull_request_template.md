## Ticket

<!-- Ticket ID from docs/implementation/tasks.json, e.g. PLT-03 — Job API. One ticket per PR. -->

Base branch: `develop` (only release PRs target `main`).

## What changed

-

## Shared contracts

- [ ] No change to `backend/app/domain/`, `backend/app/api/schemas.py`, `backend/app/recovery/ports.py`
- [ ] OR: contract changed → announced to the team, `docs/decisions.md` updated, `make contracts` run and generated files committed

## Checks

- [ ] `make check` passes locally (lint, tests, contracts-check, build)
- [ ] Only files in my owned directories changed (or the owner reviewed the cross-module change)
- [ ] Named reviewer from tasks.json requested; ticket status updated in `docs/implementation/tasks.json` (`make tasks`)
- [ ] Tenant data: queries run inside `tenant_tx`; new tenant tables have RLS ENABLE+FORCE and a two-tenant negative test (or N/A)
- [ ] Unimplemented behaviour answers 501 with ticket/owner, never fake data; real API mode never falls back to mocks
- [ ] No secrets, `.env`, SQLite files or the playbook PDF committed
- [ ] No fabricated metrics; FIXTURE / FAKE_ENGINE results are labelled and not presented as engine output

## How to verify

<!-- Commands or steps a reviewer can run. -->
