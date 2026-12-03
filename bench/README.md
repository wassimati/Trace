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

Results feed `GET /api/benchmarks/latest` (planned) and the evidence table (Aya 2).
