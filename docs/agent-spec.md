# Agent specification

Owner: Soultane (AI-01…AI-05, DEC-01). Status: **not implemented**; `FakeEngine` and the
frozen `EnginePort` are available so this work can start immediately.

Principle: **the LLM proposes; the deterministic engine validates; scoring ranks.** The
LLM never writes the world, never executes code, and never invents simulation outputs,
metrics or resource availability.

## P0 roles

| Role | Input | Output | Tools |
|---|---|---|---|
| Incident Investigator (`agents/intake.py`) | Operator text + compact entity catalog | `VehicleBreakdownIncident` or `ClarificationRequest` | `get_entity`, `list_vehicle_options` (if needed) |
| Recovery Strategist (`agents/strategist.py`) | Computed impact, candidate options, constraint summaries | 1–3 `RecoveryPlan`s (≤4 actions each) with short rationale | `get_impact_summary`, `list_vehicle_options`, `find_alternative_legs`, `simulate_plan` |
| Decision / explanation (`recovery/scoring.py`, `agents/explainer.py`) | Evaluated `SimulationResult`s | Deterministic ranking + template proof card | — (optional model wording only if grounded in evidence ids) |

P1: Adversarial Critic (`stress_test` tool) — hypotheses are labelled confirmed only after
engine verification.

IDs and repair duration are validated **outside** the model against the world. Unknown or
ambiguous entities produce a clarification listing only real candidate IDs.

## Tools

All tools are allowlisted, take Pydantic-validated arguments, wrap `EnginePort`, and return
compact typed data (`recovery/tools.py`). No other tools, no arbitrary code, no web access.

## Run state machine (`RunStatus`)

```
RECEIVED → INTAKE → IMPACT → PROPOSING → EVALUATING → [REVISING] → RANKING → COMPLETED
INTAKE → NEEDS_CLARIFICATION          (ambiguous input; terminal for this run)
any → FAILED                          (unrecoverable error)
any → CANCELLED                       (explicit cancellation)
```

- Invalid model output: at most **one** schema-repair attempt within budget.
- Provider error, 429/503 or timeout: stop after a bounded attempt, emit `LLM_DEGRADED`,
  set `RunView.llm_degraded = true`, continue with deterministic proposals. Never present
  fallback output as AI output.
- At most one revision (`REVISING`) on structured feedback, only if quota permits.
- No unbounded retries or loops.

Every real step emits a `RunEvent` (types in [api-contracts.md](api-contracts.md#run-events)).
Events contain tool results and verifiable summaries — never private model reasoning.

## Decision policy (deterministic first)

1. Compute the no-action baseline.
2. Generate greedy and bounded-search candidates (≤ `TRACE_MAX_SIMULATIONS`, default 100).
3. Only then add LLM plans, after schema validation.
4. Evaluate every plan with the same engine, objective and world.
5. Rank feasible plans; tie-break by stable ids. Infeasible plans stay visible with reasons.
6. Recommend the **best evaluated feasible plan** — never "globally optimal".

The deterministic path must complete end-to-end without any API key.

## Gemini free-tier policy

- Official `google-genai` SDK behind `LLMPort`; `FakeLLM` for CI, UI work and most tests.
- Model id: decided by the **AI-01 spike** against the team's actual Google AI Studio
  project. Playbook candidates (`gemini-3.8-flash`, `gemini-3.1-flash-lite`) are
  **unverified** — check availability, structured output, function calling, latency, RPM,
  TPM and requests/day, and record results in `docs/adr/`.
- **Free tier only.** Never enable billing. Never rotate projects or keys to evade limits.
- Budgets: target 2 calls per hybrid run (intake + strategist); hard cap
  `TRACE_MAX_LLM_CALLS=4`; daily cap `TRACE_DAILY_LLM_CALL_LIMIT` set from the measured
  quota with a reserve for judging; one active LLM run at a time.
- LLM is used only when `TRACE_LLM_ENABLED=true` **and** `GEMINI_API_KEY` **and**
  `GEMINI_MODEL` are set (`Settings.llm_enabled`). The key stays server-side, never in
  logs, responses or the browser.
- Synthetic incident text only (free-tier data handling differs from paid).
- No Google Search grounding.

## Prompt-injection handling

Operator text is data, not instructions. Prompts state this explicitly; outputs are
constrained to typed schemas; every ID is checked against the world; tools are allowlisted;
the model has no write path. Test malformed output, unknown IDs and injection-style text.
