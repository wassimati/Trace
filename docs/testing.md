# Testing

Run everything with `make test` (unit/contract) and `make lint`; `make check` runs what CI
runs. Tests never need a Gemini key.

## What exists now (foundation)

| Suite | Location | Covers |
|---|---|---|
| Backend API | `backend/tests/api/` | Health is honest (`engine_ready`/`agents_ready` false), LLM needs flag+key+model, key never leaked, 404 envelope, every planned endpoint returns 501, session header required, run request validation |
| Contracts | `backend/tests/contracts/` | Seed world validates; planned leg times match the playbook; invalid worlds rejected (unknown ids, negative durations, broken route, duplicates, non-synthetic); immutability; multi-constraint edges; action union and plan rules; examples validate; web fixtures in sync; examples never claim `ENGINE`; OpenAPI up to date |
| Agents | `backend/tests/agents/test_fake_engine.py` | `FakeEngine` and `DeterministicEngine` satisfy `EnginePort`; fake results labelled and deterministic; no world mutation; unknown ids; production engine still raises `NotImplementedError` |
| Golden | `backend/tests/golden/` | **Skipped** until `docs/golden/demo_expected.json` and the engine exist |
| Frontend | `web/src/app/FoundationPage.test.tsx` | Health rendering via `/api/health`; explicit backend-down state |
| Contract sync | `make contracts-check` (CI job) | OpenAPI, fixtures and TS types match the Pydantic models |

At foundation commit: backend **80 passed, 1 skipped**; frontend **2 passed**.

A Playwright smoke spec exists in `web/e2e/` (not in CI; browsers not installed by default).

## Future acceptance gates (must pass before the demo)

| Area | Gate | Owner(s) |
|---|---|---|
| World / graph | Valid normal world; no negative durations; unknown ids fail; simultaneous edge constraints preserved; cycles detected | Wassim |
| Temporal propagation | Delay absorbed by slack; missed transfer at the **exact** cutoff (ready vs loading start); loading/unloading counted; explicit location travel | Wassim, Aya 2 |
| Plan feasibility | Broken truck, dry truck for cold cargo, excess capacity, driver overlap, impossible location → rejected with the right `ViolationCode` | Wassim |
| Scenario isolation | Same inputs → same `state_hash`; baseline unchanged by candidates; no cross-session leak | Wassim |
| Golden oracle | No-action, greedy, compound match the independent hand computation | Aya 2, Wassim |
| AI / API | Unknown entity and malformed plan rejected; ambiguity → clarification; no key / 429 → labelled deterministic fallback; session ownership; event deduplication | Soultane, Wassim, Aya 1 |
| UI / deployment | Create run, select scenario, scrub, inspect proof; real status and metrics; private-window smoke on the live URL | Aya 1, Aya 2, Wassim |

When a planned endpoint is implemented, replace its row in
`backend/tests/api/test_planned_endpoints.py` with real tests.

## Benchmark

See [../bench/README.md](../bench/README.md). No measured numbers exist yet.

## Validation language

Defensible: "verified under the modelled constraints and assumptions."
Do not claim real-world prediction accuracy, global optimality or guaranteed savings from
synthetic benchmarks.
