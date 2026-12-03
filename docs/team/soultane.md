# Soultane — AI Agents & Decision Engine

> TRACE receives an operational disruption (P0: a pre-departure truck breakdown), computes the
> cascading consequences over the day with a deterministic simulator, evaluates alternative
> recovery plans on isolated copies of the world, and recommends the best evaluated feasible
> plan with verifiable evidence. *The AI understands and proposes; the deterministic engine
> simulates and validates; the decision layer ranks.*

**Role:** you own the agent subsystem (intake, strategist, orchestration on the Gemini free
tier) and the deterministic decision layer (greedy, bounded search, scoring, benchmark).
The goal is reliable AI behaviour under a free quota, not many model calls. One of four
equal contributors.

**Branch:** `feat/soultane-ai-agents`

## Owned directories

```text
backend/app/agents/        (llm_port, gemini_adapter, fake_llm, budget, intake,
                            strategist, orchestrator, explainer, prompts/)
backend/app/recovery/      (greedy, search, scoring, tools, fake_engine)
backend/tests/agents/
bench/
```
Shared contract (change only with team announcement): `backend/app/recovery/ports.py`.

## Implement / do not implement

| Implement | Do NOT implement |
|---|---|
| Gemini spike, LLMPort, adapter, FakeLLM, budget | The simulator or its metrics (Wassim) |
| Incident Investigator (text → typed incident / clarification) | HTTP routes, persistence (Wassim) |
| Greedy baseline, bounded search, scoring, ranking | UI (Aya 1, Aya 2) |
| Strategist + allowlisted tools, one bounded revision | Adversarial critic, uncertainty (P1) |
| Orchestrator state machine, real RunEvents, fallback, benchmark | Paid APIs, billing, key rotation, Anthropic SDK |

## Technologies

Python 3.12 · uv · Pydantic v2 · official `google-genai` SDK (installed) · asyncio
(`asyncio.to_thread` for engine calls) · pytest · Ruff.

**Free tier only.** `TRACE_LLM_ENABLED=false` by default; LLM use needs flag + `GEMINI_API_KEY`
+ `GEMINI_MODEL` (`Settings.llm_enabled` in `backend/app/config.py`). Your AI-01 spike decides
the model id — do not assume any model from earlier documents is available. Never enable
billing, never rotate projects/keys to evade limits, synthetic data only, key server-side only.

## Shared contracts

| What | Where |
|---|---|
| EnginePort (frozen v1) | `backend/app/recovery/ports.py`: `impact`, `evaluate`, `options_for_leg`, `alternatives`; errors `UnknownEntityError`, `EngineInputError`. Synchronous, deterministic, snapshot-isolated; infeasibility returned as `violations`, never raised. **The engine does not rank — you do.** |
| FakeEngine | `backend/app/recovery/fake_engine.py` — contract development only; results have `origin=FAKE_ENGINE`; never in demo, README, benchmark or golden files |
| Production engine | `backend/app/engine/simulator.py` `DeterministicEngine` — currently raises `NotImplementedError` (Wassim, SYS-03) |
| Actions & plans | `backend/app/domain/actions.py`: `ReassignLegs`, `TransferShipment`, `HoldDeparture`, `NoAction`, `RecoveryAction` (discriminated union), `RecoveryPlan` (≤4 actions), `PlanSource` |
| Incident | `backend/app/domain/incident.py`: `VehicleBreakdownIncident`, `ClarificationRequest` |
| Results | `backend/app/domain/results.py`: `SimulationResult`, `ScenarioMetrics`, `ScenarioSummary`, `Recommendation`, `VehicleOption`, `LegOption`, `ConstraintViolation` |
| Run events | `backend/app/domain/events.py`: `RunEvent`, `RunStatus`, `RunEventType` |
| API | `backend/app/api/schemas.py`: `CreateRunRequest`, `RunView`, `LlmUsage`, `RunMode` |
| Fixture | `backend/app/data/worlds/demo_mini.json`, `backend/app/data/scenarios/*.json` |

## Dependencies on other members

* **Wassim:** real `DeterministicEngine` (SYS-03/04) and the API/persistence that calls your orchestrator (SYS-05). Pair on integration on 4 Dec. Until then use `FakeEngine`.
* **Aya 1:** renders your `RunEvent`s and `RunView`; agree event summaries and degraded/clarification semantics.
* **Aya 2:** displays benchmark results; agree the `bench/results/` JSON shape.

## Mock data
* `FakeEngine()` implements EnginePort with stable placeholder numbers (`origin=FAKE_ENGINE`).
* Write `FakeLLM` (AI-02) so CI and most tests never need a key.
* Contract examples: `docs/contracts/examples/run_events.json`, `run_view_*.json` (`origin=FIXTURE`).

## Run your subsystem

```bash
make setup
make test-backend                     # all pytest
cd backend && uv run pytest tests/agents
make lint                             # ruff + frontend checks (or: cd backend && uv run ruff check .)
make check
# Live Gemini spike only with your own local key in <repo>/.env (git-ignored):
#   TRACE_LLM_ENABLED=true  GEMINI_API_KEY=...  GEMINI_MODEL=<verified id>
```

## Tickets (19 h implementation + 5 h integration/QA/demo ≈ 24 h)

### AI-01 — Gemini free-tier provider spike (2 h)
* **Depends on:** your own Google AI Studio free project/key (never committed).
* **Files:** `docs/adr/000X-gemini-free-tier.md` (results), optional throwaway script outside `app/`.
* **Acceptance:** actual model availability, structured JSON output, function calling (tested separately), latency, RPM/TPM/RPD from AI Studio documented; one valid typed incident and one typed plan produced; no billing enabled; recommend `GEMINI_MODEL` and `TRACE_DAILY_LLM_CALL_LIMIT` with a judging reserve.
* **Fallback:** document "provider unavailable" and proceed deterministic-only.

### AI-02 — Provider abstraction & reliability (3 h)
* **Files:** `agents/llm_port.py`, `agents/gemini_adapter.py`, `agents/fake_llm.py`, `agents/budget.py`, `tests/agents/`.
* **Acceptance:** typed `LLMPort`; capped calls per run (`TRACE_MAX_LLM_CALLS`) and per day; timeout; bounded retries; typed provider-unavailable error on 429/503/timeout; one schema-repair attempt within budget; keys never logged.
* **Tests:** FakeLLM success, budget exhaustion, timeout → degraded, malformed output → repair → reject.
* **Fallback:** FakeLLM + deterministic mode only; adapter later.

### AI-03 — Incident Investigator (3 h)
* **Files:** `agents/intake.py`, `agents/prompts/`, tests.
* **Acceptance:** free text → `VehicleBreakdownIncident` or `ClarificationRequest`; IDs and repair duration validated outside the model against the world; unknown/ambiguous entities → clarification (with real `candidate_ids`); malformed data rejected; text treated as data (prompt-injection safe).
* **Tests:** unknown ID, ambiguous truck, injection attempt, missing repair time.
* **Fallback:** structured incident input only (UI form); free text disabled with an explicit message.

### DEC-01 — Deterministic recovery proposals (4 h)
* **Files:** `recovery/greedy.py`, `recovery/search.py`, `recovery/scoring.py`, tests.
* **Acceptance:** no-action baseline, greedy plan, bounded search (≤ `TRACE_MAX_SIMULATIONS`, ~100); typed actions; all plans evaluated with the same engine, world and objective; infeasible plans never ranked; rank by `objective_eur`, then critical breaches, then stable id; reproducible.
* **Tests:** run against FakeEngine now; against the real engine once SYS-03 lands.
* **Fallback:** no-action + greedy + a small fixed candidate list.

### AI-04 — Recovery Strategist & tools (4 h)
* **Files:** `agents/strategist.py`, `recovery/tools.py`.
* **Acceptance:** allowlisted tools only (`get_impact_summary`, `list_vehicle_options`, `find_alternative_legs`, `simulate_plan`) wrapping EnginePort; 1–3 typed plans (≤4 actions); every plan evaluated by the engine; one revision on structured feedback if quota permits; never invents metrics or availability.
* **Tests:** invalid plan from FakeLLM rejected with violations; budget respected.
* **Fallback:** single strategist call, no revision; deterministic plans still compete.

### AI-05 — Orchestration & evaluation (3 h)
* **Files:** `agents/orchestrator.py`, `agents/explainer.py`, `bench/`.
* **Acceptance:** state machine RECEIVED → INTAKE → IMPACT → PROPOSING → EVALUATING → [REVISING] → RANKING → COMPLETED (or NEEDS_CLARIFICATION / FAILED / CANCELLED); emits real `RunEvent`s; deterministic proposals first; LLM failure → `LLM_DEGRADED` + deterministic fallback that finishes without a key; usage accounting (`LlmUsage`); 8–12 case benchmark including an expanded-search baseline at comparable compute; report all outcomes, including losses.
* **Tests:** end-to-end with FakeEngine + FakeLLM; fallback without key.
* **Fallback:** deterministic-only runs, recorded live runs clearly labelled.

## Required tests before each PR
`make check`. CI never has a Gemini key — all tests must pass without one.

## Commit & PR
```bash
git switch feat/soultane-ai-agents && git pull
git add backend/app/agents backend/tests/agents && git commit -m "feat(ai-02): LLMPort with budget"
make check && git push
# PR into main with .github/pull_request_template.md
```

## Integration
Wassim's API calls your orchestrator for `POST /api/runs`; your orchestrator calls the engine
through EnginePort; your `RunEvent`s and `Recommendation` are rendered by Aya 1 and your
scenarios are overlaid by Aya 2.

## Coding-assistant kickoff prompt

```text
You are helping Soultane (AI Agents & Decision Engine) on TRACE.
1. Read CLAUDE.md, docs/team/soultane.md, docs/architecture.md, docs/api-contracts.md and
   docs/agent-spec.md.
2. Run `git status` and confirm the branch is feat/soultane-ai-agents (or cut from it).
3. Inspect backend/app/recovery/ports.py, fake_engine.py, backend/app/domain/ and agents/.
4. Implement ONLY Soultane's tickets, in order: AI-01, AI-02, AI-03, DEC-01, AI-04, AI-05.
   Work only in backend/app/agents, backend/app/recovery (except ports.py), backend/tests/agents
   and bench/. Do not edit engine, API, persistence or frontend code without coordination.
5. Gemini free tier only via google-genai; never enable billing; never commit keys; bounded
   calls and retries; all tests must pass with no API key.
6. Never fabricate metrics; never treat FAKE_ENGINE or FIXTURE results as real.
7. Run `make check` before every commit.
8. If EnginePort or any shared domain/API model must change, stop and ask me first.
