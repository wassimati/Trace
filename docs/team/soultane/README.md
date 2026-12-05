# Soultane — v2 work package

Workstream: **AI and decision intelligence**. GitHub: `SoultaneRaqi`. Branch: `feat/v2-soultane-ai-decision` (created from the
foundation commit; merge into `develop` through pull requests, never directly into `main`).
All four members are equal: owning a module means you are responsible for it, not in charge
of anyone.

## Start here (in this order)

1. **AI-06** — Benchmark forensics: store proposed plans and prompts; explain the EUR 3,075 plateau (reviewer: Aya 1)
2. **AI-09** — Pareto set, lexicographic tie-break, SearchCoverage, exhaustive certificate on small worlds (reviewer: Aya 1)
3. **AI-07** — Search-guided Gemini revision with baseline retention (reviewer: Aya 1)
4. **AI-11** — My Plan backend (needs PlanSource OPERATOR contract change) (reviewer: Wassim)

The full list, with dependencies, paths and acceptance criteria, is in [TASKS.md](TASKS.md),
which is generated from `docs/implementation/tasks.json`. To update a status, edit the JSON and
run `make tasks`.

## What you own

- `backend/app/agents/, backend/app/recovery/` (except the frozen ports.py)
- `backend/tests/agents/, bench/`
- `handlers for AI/analysis-explanation endpoints in backend/app/api/v2/` (new module per area, e.g. ai.py)

Do not edit another member's directories without their agreement. If you must, say so in the PR
and ask that member to review.

## Contracts

- You consume: RecoveryPlan/RecoveryAction (v1, reused), WorldSnapshotV2 via adapter, ScenarioDetail.
- You produce: ParetoResult, SearchCoverage, ContrastiveExplanation, ActionAttribution, IncidentDraft (intake), My Plan evaluation.
- Frozen contracts and the change process: [FREEZE.md](../../contracts/FREEZE.md),
  [CHANGE_PROCESS.md](../../contracts/CHANGE_PROCESS.md). Endpoints: [ENDPOINT_CATALOG.md](../../contracts/ENDPOINT_CATALOG.md).
- Who is waiting on you: Aya 1 (TEN-09 uses your benchmark), INT-01 (needs AI-10).
- Explicit responsibilities: LLM budgets and global quota (AI-13), benchmark honesty (AI-06/AI-08).

## Read before coding

1. `CLAUDE.md` (rules) and this folder.
2. `docs/architecture/README.md`, `docs/architecture/capability-map.md`.
3. The ADRs your tickets cite (`docs/adr/0003`–`0011`).
4. Your specs: `docs/implementation/FEATURE_SPECS.md`, `AI_PLAN.md`, `GATES.md`.
5. `docs/decisions.md` (fixture assumptions FX-xx).

## Daily loop

```bash
git switch feat/v2-soultane-ai-decision && git pull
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
