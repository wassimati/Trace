# ADR 0002: Gemini free-tier spike (AI-01)

Status: **Proposed, needs team review.** Run on 2026-12-03 with `bench/provider_spike.py`.

| Model | Structured output | Function calling | Latency | RPM | TPM | Requests/day |
|---|---|---|---|---|---|---|
| gemini-3.8-flash | not tested | not tested | one attempt: ServerError | 5 | 250K | 20 |
| gemini-3.1-flash-lite | intake and plan OK | returned a call | intake 2.6 s, plan 10.5 s | 15 | 250K | 500 |

Limits as shown in the team's AI Studio project.

- `GEMINI_MODEL=gemini-3.1-flash-lite`
- `TRACE_DAILY_LLM_CALL_LIMIT=300` (in-memory counter), keeping a development and judging reserve.

A valid AI plan is not necessarily a good one: it is always ranked against deterministic plans.

No billing enabled: [x] confirmed by Soultane.
