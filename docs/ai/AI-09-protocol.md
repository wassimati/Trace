# AI-09: pre-registered evaluation of strategist/2 (written before any live run)

Registered 2026-12-12, before any strategist/2 request to a model. Nothing below may change
after the first live AI-09 run; a change means a new protocol version (AI-09b) and a new run.
AI-08 (strategist/1) is a separate evaluation and is not affected.

**Question.** In a V2 AI-assisted recover analysis, does strategist/2 find plans at least as
good as TRACE's deterministic search alone, given **the same total number of engine
evaluations**?

| Item | Fixed value |
|---|---|
| Model | `gemini-3.1-flash-lite`, free tier, shared daily budget (D-90) |
| Strategy under test | `strategist/2` exactly as in the commit that adds this file (prompt version `strategist/2`) |
| Cases | the 6 AI-08 held-out cases (`held_out_hash` 838180c7fcaa0ca6), engine 1.0.0, synthetic data |
| Repeats | 3 per case (18 runs) |
| AI arm | deterministic recover (`compute_recover`, search budget 100) + strategist/2 (menu ≤ 40 evaluations, ≤ 2 model calls, combinations evaluated by the engine); its total engine evaluations are counted |
| Control arm | deterministic recover alone with search budget = **the AI arm's total evaluations** for the same run |
| Objective | the engine's objective (EUR), critical breaches first, then cost (`rank`) |
| Valid run | the model answered (no budget refusal, timeout or provider error); invalid runs are reported and never counted |
| Primary outcome | share of valid runs where the AI arm's best plan ≤ control's best plan |
| Gate | share ≥ 0.9, no run with more critical breaches than the control, all 18 runs valid (incomplete = not passed) |
| Secondary (reported, no gate) | strictly better count; how often the best plan is an AI plan; AI plans workable/proposed; requests per run; menu coverage of each case's best known plan (deterministic, computed before the run) |

Procedure: implement the harness (`bench/ai09.py`, offline-tested with FakeLLM, `--fake` run
first) in a commit **before** the first live run; spread live runs over days within the 20/day
limit exactly as AI-08 (`--cases`, combiner with identical conditions); publish all files,
including invalid runs. Results are reported as measured, pass or fail.

Status: **not run; no request spent.** Harness committed: `bench/ai09.py` (offline tests
`backend/tests/agents/test_ai09.py`; a live run refuses another model, a changed
`strategist_v2.py` (sha256 pinned at 56565de8…) or a missing shared budget). The `--fake` run
(FakeLLM, 18/18, not a result) only checks the harness.

Interpretation fixed with the harness, before any run (the protocol's own words): a reply
that fails validation is an answer, so the run is valid and its AI arm has no AI plan; the
"best known plan" for menu coverage is the exhaustive enumeration's best (AI-08's
certificate). Control budget = the AI arm's total evaluations, so the control also spends
its no-action and greedy evaluations on top (in the control's favour).

Menu coverage, computed 2026-12-12 before any request (deterministic): all 6 cases covered,
best known EUR 65 in each, menu size 12. Note for reading the result later: on
`v2_early_0745` the deterministic search alone stops at EUR 160 (AI-08 runs and `--fake`).
