# Aya 1 — v2 work package

Workstream: **Tenant operations, identity, CRUD, imports, approval UI, app shell**. GitHub: `ayaAhd123`. Branch: `feat/v2-aya1-tenant-operations` (created from the
foundation commit; merge into `develop` through pull requests, never directly into `main`).
All four members are equal: owning a module means you are responsible for it, not in charge
of anyone.

## Start here (in this order)

1. **TEN-09** — Honest AI page: benchmark results from /api/benchmarks/latest and what AI did in this run (reviewer: Aya 2)
2. **INT-02** — Demo video, README pitch and judging walkthrough (all four contribute) (reviewer: Aya 2)
3. **TEN-01** — App shell v2: org scope, auth routes, feature flags; real API mode never falls back to mocks (reviewer: Aya 2)
4. **TEN-02** — Identity: OIDC adapter behind IdentityPort, BFF secure session, permission dependency (reviewer: Wassim)

The full list, with dependencies, paths and acceptance criteria, is in [TASKS.md](TASKS.md),
which is generated from `docs/implementation/tasks.json`. To update a status, edit the JSON and
run `make tasks`.

## What you own

- `web/src/{app,ui,api,styles,mocks}/, web/src/state/session.ts, web/src/features/{overview,incident,trace,scenarios,decision}/` (as before)
- `backend/app/identity/` (IdentityPort, OIDC adapter, BFF session)
- `backend/app/{network,imports,notifications}/` (new)
- `handlers for identity/org/network/import/snapshot-activation endpoints in backend/app/api/v2/`

Do not edit another member's directories without their agreement. If you must, say so in the PR
and ask that member to review.

## Contracts

- You consume: TenantContext, PERMISSIONS, ImportValidationReport (+ codes), WorldSnapshotV2 item schemas, JobView/JobEvent, DecisionRecord.
- You produce: identity + memberships, network records, imports, snapshot activation, approval UI, acknowledgement links.
- Frozen contracts and the change process: [FREEZE.md](../../contracts/FREEZE.md),
  [CHANGE_PROCESS.md](../../contracts/CHANGE_PROCESS.md). Endpoints: [ENDPOINT_CATALOG.md](../../contracts/ENDPOINT_CATALOG.md).
- Who is waiting on you: Aya 2 (RES-06 needs TEN-03), INT-01 (needs TEN-06).
- Explicit responsibilities: Notifications/driver acknowledgement links (TEN-08); identity provider choice after the EU data-residency check.

## Read before coding

1. `CLAUDE.md` (rules) and this folder.
2. `docs/architecture/README.md`, `docs/architecture/capability-map.md`.
3. The ADRs your tickets cite (`docs/adr/0003`–`0011`).
4. Your specs: `docs/implementation/FEATURE_SPECS.md`, `AI_PLAN.md`, `GATES.md`.
5. `docs/decisions.md` (fixture assumptions FX-xx).

## Daily loop

```bash
git switch feat/v2-aya1-tenant-operations && git pull
git merge origin/develop        # stay close to integration
make check                      # lint, tests, contracts-check, build: what CI runs
make platform-test              # if you touched PostgreSQL code (needs Docker)
git push                        # then open or update a PR into develop
```

## Definition of done (every ticket)

- Acceptance criteria in TASKS.md are met and tested; `make check` passes and CI is green.
- Only `ENGINE` results appear as product numbers. Anything else is labelled `FIXTURE` or `FAKE_ENGINE`.
- Planned behaviour still answers `501 NOT_IMPLEMENTED`. Nothing fakes success.
- Reviewed and approved by the named reviewer; the status in `tasks.json` is updated.
