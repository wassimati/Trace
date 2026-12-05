# Wassim — v2 work package

Workstream: **Engine and platform**. GitHub: `wassimati`. Branch: `feat/v2-wassim-engine-platform` (created from the
foundation commit; merge into `develop` through pull requests, never directly into `main`).
All four members are equal: owning a module means you are responsible for it, not in charge
of anyone.

## Start here (in this order)

1. **PLT-07** — Deploy the v0.2-stable demo on an approved free host, warm-up and smoke (reviewer: Soultane)
2. **PLT-01** — Contract freeze sign-off: v2 contracts, endpoint catalog, change process (all four review) (reviewer: Soultane)
3. **ENG-01** — Engine evaluates WorldSnapshotV2 natively (multi-day, minor units) keeping v1 goldens (reviewer: Soultane)
4. **PLT-03** — Job API: POST/GET/cancel + resumable SSE on JobStore (reviewer: Soultane)

The full list, with dependencies, paths and acceptance criteria, is in [TASKS.md](TASKS.md),
which is generated from `docs/implementation/tasks.json`. To update a status, edit the JSON and
run `make tasks`.

## What you own

- `backend/app/{domain,engine,api,persistence,data}/` (v1, as before)
- `backend/app/domain/v2/` (shared contracts: change process applies)
- `backend/app/{platform,jobs}/, backend/migrations/, backend/alembic.ini`
- `backend/app/api/v2/{catalog,routes,schemas}.py` (endpoint infrastructure; handlers live with their ticket owner)
- `backend/tests/{engine,api,platform,architecture,contracts}/`
- `ops/, compose.yaml, Dockerfile, Makefile, .github/workflows/, scripts/`

Do not edit another member's directories without their agreement. If you must, say so in the PR
and ask that member to review.

## Contracts

- You consume: —.
- You produce: WorldSnapshotV2 + adapter, JobStore/JobView/JobEvent, analyses/decisions endpoints, PostgreSQL repositories.
- Frozen contracts and the change process: [FREEZE.md](../../contracts/FREEZE.md),
  [CHANGE_PROCESS.md](../../contracts/CHANGE_PROCESS.md). Endpoints: [ENDPOINT_CATALOG.md](../../contracts/ENDPOINT_CATALOG.md).
- Who is waiting on you: Aya 1 (TEN-02/04/05 need PLT-02/PLT-03), Soultane (AI-13 needs PLT-02), Aya 2 (RES-03/04 need ENG-01/ENG-05).
- Explicit responsibilities: Deployment, fuel/geo adapters (PLT-09), monitoring backend (PLT-06), backups (PLT-08).

## Read before coding

1. `CLAUDE.md` (rules) and this folder.
2. `docs/architecture/README.md`, `docs/architecture/capability-map.md`.
3. The ADRs your tickets cite (`docs/adr/0003`–`0011`).
4. Your specs: `docs/implementation/FEATURE_SPECS.md`, `AI_PLAN.md`, `GATES.md`.
5. `docs/decisions.md` (fixture assumptions FX-xx).

## Daily loop

```bash
git switch feat/v2-wassim-engine-platform && git pull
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
