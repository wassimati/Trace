# Benchmark

Owner: **Soultane** (AI-05). Status: **one real benchmark run** (`results/20261204T231419Z.json`), see Findings.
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

## Findings, 2026-12-05 (results/20261205T163043Z.json)

- Real engine, synthetic data, gemini-3.1-flash-lite, one run per case.
- Search was at least as good as the AI in 14 of 14 cases.
- Main AI failure: it moves cargo to L-14 but never holds L-30. See `docs/implementation/AI_PLAN.md`.
- The intake score (5/5) measures the rule-based parser, not Gemini.

## Findings, search-guided revision (AI-07), 2026-12-05
- Real engine, synthetic data, gemini-3.1-flash-lite, one run per case: results/guided/20261205T165821Z.json
- Final best equalled the deterministic best and the search-only control in 14 of 14 cases.
- no_dry_truck and small_dry_truck stayed at EUR 160 (expanded search finds EUR 75).
- The revision stays experimental and is not used by the app. Cases were already inspected.
