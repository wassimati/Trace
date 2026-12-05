# Benchmark

Owner: **Soultane** (AI-05). Status: **no benchmark results exist yet.**
`bench/results/` receives JSON only from real runs of the engine (`origin: ENGINE`) — never
fixtures, FakeEngine output or playbook expectations.

## Plan

- 8–12 reproducible cases: no action, greedy, bounded search, hybrid (LLM). Include the
  independent oracle case, sufficient slack, no eligible truck, future commitment, bad
  capacity, ambiguous text, and a case with no goal-achieving plan.
- Freeze some cases before tuning (held-out set).
- Compare: objective €, late / unfulfilled shipments, critical breaches, hard-violation
  rate, wall time, candidate and simulation count, LLM API calls and tokens.
- **Fairness:** add an expanded deterministic search at comparable compute effort, so the
  hybrid is not rewarded merely for evaluating more plans.
- Report every outcome, including cases where AI does not help or loses.
- Run AI cases only within the measured free quota; record model id and date.

Results feed `GET /api/benchmarks/latest` (implemented: newest valid report) and the evidence table (Aya 2).

## Findings, 2026-12-04 (results/20261204T231419Z.json)
Real engine (origin ENGINE), synthetic data, gemini-3.1-flash-lite, one run per case.
- Deterministic search beat the best AI plan in 13 of 14 cases and tied in 1.
- Greedy beat the AI in 11 of the 12 cases where greedy found a plan.
- The AI plan was worse than no action in 3 cases. The recommendation ranks all plans together.
- Expanded search beat normal search in 2 cases (EUR 75 vs 160): the bounded search is not optimal.
- Held-out cases had already been run once with the AI before the action-format fix.
- The status line "no benchmark results exist yet" above is superseded by this section.
