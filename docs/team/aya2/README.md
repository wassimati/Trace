# Aya 2 — v2 work package

Workstream: **Resilience, verification, N-1, graphs, oracles, e2e, observability dashboards**. GitHub: `Itsayael9`. Branch: `feat/v2-aya2-resilience-verification` (created from the
foundation commit; merge into `develop` through pull requests, never directly into `main`).
All four members are equal: owning a module means you are responsible for it, not in charge
of anyone.

## Start here (in this order)

1. **RES-01** — Independent re-check of golden v2 (transfer/hold) and sign-off of the v1 oracle (reviewer: Wassim)
2. **RES-08** — Real-API end-to-end test (Playwright against the built image) in CI (reviewer: Wassim)
3. **RES-02** — N-1 vulnerability scan on the demo world (engine v1 via adapter) -> VulnerabilityReport (reviewer: Wassim)
4. **RES-06** — Two-tenant negative tests (API + UI): IDOR, SSE, imports, jobs (reviewer: Wassim)

The full list, with dependencies, paths and acceptance criteria, is in [TASKS.md](TASKS.md),
which is generated from `docs/implementation/tasks.json`. To update a status, edit the JSON and
run `make tasks`.

## What you own

- `web/src/features/{graph,timeline,inspector,evidence}/, web/src/state/workspace.ts, web/e2e/` (as before)
- `docs/golden/, backend/tests/golden/, backend/tests/contracts/golden_v2/` (verification)
- `backend/app/resilience/, backend/tests/resilience/` (new)
- `ops/observability/grafana/dashboards/`

Do not edit another member's directories without their agreement. If you must, say so in the PR
and ask that member to review.

## Contracts

- You consume: VulnerabilityReport, RobustnessReport, SafetyEnvelope, ScenarioDetail, engine v1 via the adapter, /metrics.
- You produce: N-1 scan, safety envelope, robust grid, graph views, two-tenant negative tests, real-API e2e, dashboards.
- Frozen contracts and the change process: [FREEZE.md](../../contracts/FREEZE.md),
  [CHANGE_PROCESS.md](../../contracts/CHANGE_PROCESS.md). Endpoints: [ENDPOINT_CATALOG.md](../../contracts/ENDPOINT_CATALOG.md).
- Who is waiting on you: INT-01 (needs RES-06); everyone relies on your independent oracles.
- Explicit responsibilities: Security negative tests (RES-06) and dashboards (RES-07); monitoring backend is Wassim's PLT-06.

## Read before coding

1. `CLAUDE.md` (rules) and this folder.
2. `docs/architecture/README.md`, `docs/architecture/capability-map.md`.
3. The ADRs your tickets cite (`docs/adr/0003`–`0011`).
4. Your specs: `docs/implementation/FEATURE_SPECS.md`, `AI_PLAN.md`, `GATES.md`.
5. `docs/decisions.md` (fixture assumptions FX-xx).

## Daily loop

```bash
git switch feat/v2-aya2-resilience-verification && git pull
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
