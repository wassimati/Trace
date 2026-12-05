# ADR 0009 — AI scope, data policy and baseline retention

- Status: Accepted
- Date: 2026-12-05
- Related: `0002-gemini-free-tier-spike.md` (sprint record), [../agent-spec.md](../agent-spec.md)

## Context

The recovery orchestrator (`backend/app/agents/`, `backend/app/recovery/`) runs a bounded
deterministic search and can optionally call a Gemini strategist through `LLMPort`. Every
proposal is a typed `RecoveryPlan` evaluated by the deterministic engine.

The team's own benchmark (`bench/`, served by `GET /api/benchmarks/latest`) found that
deterministic search was as good as or better than the LLM strategist in every case
measured. The AI's demonstrated value is in intake (free text to a typed incident, with
clarification) and explanation, not in plan quality.

Runtime AI uses the Gemini free tier only. Its terms allow Google to use free-tier content
and do not allow free-tier use for services offered to users in the EEA, the UK or
Switzerland. Real customer incidents therefore cannot be sent to it.

## Decision

1. **Gemini free tier only, and only for synthetic data.** No paid provider, no billing, no
   key or project rotation to evade quota. Real tenant data is never sent to the free tier.
2. **Deterministic mode is a complete product.** Every workflow works with the LLM disabled;
   the UI states when AI was not used.
3. **LLM output is only a typed proposal.** It is validated by Pydantic, then evaluated by
   the deterministic engine. No model-generated code is executed. Tools available to the
   model are read-only and bound to one snapshot.
4. **Baseline retention.** The best plan found by deterministic search is **always kept**
   in the candidate set. The AI can **only add** candidates; it can never remove, replace
   or re-rank the baseline. Ranking is done by the deterministic scoring code.
5. Each run records whether an AI candidate changed the recommendation, so the benefit is
   measured, not assumed.
6. LLM calls are bounded: per-run call limit, persistent global daily quota, timeouts and
   no unbounded retries. In the platform track, calls use durable reservations
   ([ADR 0005](0005-durable-jobs.md)); outputs are stored for replay
   ([ADR 0007](0007-world-snapshot-v2-and-engine.md)).
7. Tests and CI use a fake LLM and must never need a key.

## Consequences

- An AI failure, quota exhaustion or a bad proposal can never make the recommendation worse
  than the deterministic baseline.
- Authenticated tenants with real data run in deterministic mode until a data-protected
  provider is approved by a separate team decision.
- Benchmark and demo figures come only from `ENGINE` results; AI contribution is reported
  honestly, including when it is zero.
- Incident free text is treated as data, never as instructions (prompt-injection guard).

## Alternatives rejected

| Alternative | Why rejected |
|---|---|
| LLM chooses the plan | Not reproducible or auditable; benchmark does not support it |
| LLM critic or judge agent | The engine is the judge; a model critic adds calls without adding truth |
| Executing model-generated heuristics | Violates the rule that no model-generated code runs |
| Paid provider for real data now | Not approved; no budget; requires a data-protection review |
| Agent framework as the orchestrator (LangGraph) | See [ADR 0004](0004-modular-monolith-and-workers.md) |

## Revisit criteria

- The team approves a data-protected provider tier for real data (budget and legal review
  recorded as a new ADR).
- Benchmark shows AI-seeded candidates beating search at an equal simulation budget on a
  published case set; then AI may get a larger search role, still without replacing the
  baseline.
