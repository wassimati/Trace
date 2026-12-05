# AI plan: diagnosis, redesign and evaluation

Status: **plan only.** Owner of the AI-\* family: Soultane. Principle: *AI proposes, the engine
simulates, constraints verify, evidence explains, humans decide.* The deterministic mode is the
complete product; everything here is an optional addition that must earn its place by measurement.

---

## (a) Diagnosis of the existing benchmark

Source: `bench/results/20261204T231419Z.json` (one real run, `origin: ENGINE`,
model `gemini-3.1-flash-lite`, synthetic data), with `bench/run.py` (runner) and `bench/README.md`.
Every figure below was recomputed from the JSON for this document.

### What the run did (from `bench/run.py` and the agents code)

- 14 cases: 10 tuning cases and 4 held-out cases (`heldout_*`, frozen 2026-12-04), all derived from
  the demo world `demo_mini` with one parameter changed per case.
- Arms per case: no action; greedy; bounded beam search (budget 100 evaluations, beam width 6);
  expanded beam search (budget 1,000, width 20); LLM. The LLM arm calls the normal hybrid run and
  then keeps **only the plans whose source is the LLM**, so it measures the LLM's own proposals,
  not the final hybrid recommendation (which ranks all candidates together and therefore could
  not be worse than search).
- Revision logic (`agents/orchestrator.py`): a second LLM call happens only if **no** AI plan was
  feasible. Tool results are serialised into the prompt (`recovery/tools.py: Toolbox.context`);
  native function calling is not used (`agents/strategist.py` says so in its docstring).
- The intake score comes from `intake_report()`, which calls `investigate(world, text)`
  **without an LLM**, i.e. the regular-expression parser, not Gemini.
- The JSON has no `meta` block (no git commit, budgets or wall time recorded in the file); the
  budgets above are taken from the current `bench/run.py`. One run per case, no repeats.

### Verified figures

| Claim checked | Verified value | Status |
|---|---|---|
| LLM made one call and one plan per case, no revision | `llm_calls = 1`, `llm_plans = 1`, `llm_infeasible = 0`, `degraded = false` in all 14 cases; revision never triggered because every AI plan was feasible | Confirmed |
| LLM scored €3,075 in 12 of 14 cases | 12 cases at €3,075; `repair_unknown` €3,215; `no_eligible_truck` €3,300 | Confirmed |
| Shape of the LLM plan | In all 14 cases: 1 shipment unfulfilled, 1 critical breach, 0 hard violations; action cost €75 in 13 cases (€0 in `no_eligible_truck`) | Added |
| LLM worse than no action in 3 cases | `repair_10_slack` (€3,075 vs €0), `repair_30` (€3,075 vs €3,000), `loose_deadlines` (€3,075 vs €3,000); equal to no action in `no_eligible_truck` (€3,300) | Confirmed |
| Deterministic search ≥ LLM in 14/14 | Bounded search strictly better in 13, equal in 1 (`no_eligible_truck`, both €3,300) | Confirmed |
| Critical breaches | LLM 1 in all 14; bounded search 0 in 13, 1 in `no_eligible_truck` | Added |
| Expanded beat bounded search in 2 cases (75 vs 160) | `no_dry_truck` and `small_dry_truck`: €75 vs €160; equal in the other 12; never worse | Confirmed |
| Intake 5/5 | 5 of 5 as expected (`clear_report` no question; 4 ambiguous reports asked for clarification) | Confirmed, **but measured on the no-key parser, not on Gemini** |
| Evaluations used | Bounded: 100 in every case (1,400 total). Expanded: 110–361 per case (4,590 total). LLM arm: 1 plan evaluated per case (inferred from `llm_plans`; not recorded as a count) | Added |
| Wall time | Bounded 69–278 ms; expanded 196–763 ms per case; LLM latency **not recorded** | Added |
| Tokens | Input 1,644–1,962 per case (26,320 total); output 111–307 (3,176 total) | Added |
| Greedy vs LLM | Greedy found no plan in 2 cases (`no_eligible_truck`, `short_driver_shift`); it beat the LLM in 11 of the remaining 12 (not in `heldout_slow_transfer`, €4,660 vs €3,075) | Matches `bench/README.md` |

Consequences for any future claim:

- The comparison was **not budget-matched**: the LLM arm had one evaluated plan per case, search
  had 100 to 361. The result says "one unrevised LLM guess loses to 100 evaluations", not "LLMs
  cannot help".
- The proposed plans themselves are **not stored** in the JSON, so "the same plan every time" is
  suggested by identical metrics but not proven. The next run must store each plan's actions.
- `bench/README.md` notes that the held-out cases had already been run once with the AI before an
  action-format fix, so they are only partly held out. New held-out cases are needed.
- One run, one model, one world family: no variance estimate is possible.

---

## (b) Hypotheses for the €3,075 plateau (to be tested, not conclusions)

| # | Hypothesis | How to test it |
|---|---|---|
| H1 | **The prompt context barely varies between cases**, so the model returns the same plan. Most case edits (repair time, shift end, capacity) may be absent from or buried in `Toolbox.context`. | Diff the serialised prompt across the 14 cases; log and store each returned plan; check whether the changed field appears in the prompt. |
| H2 | **The model never sees search results.** It proposes from scratch against a search that evaluates 100 plans. | Arm "search-guided LLM" (below) vs "LLM-only" at matched budget. |
| H3 | **Revision triggers only on infeasibility.** A feasible but expensive plan (€3,075, one critical breach) never gets feedback. | Arm "LLM + revision" where feedback is also sent when the plan is feasible but worse than the best known plan or has critical breaches. |
| H4 | **Tools are pasted, not called.** The model cannot ask "what if I hold L-30 by 10 minutes?" before answering. | Arm with native, budgeted function calling of read-only tools vs pasted context, same budget. |

A hypothesis is accepted or rejected only from benchmark runs specified in (d). No prompt or
search tuning may use the new held-out cases.

### Evidence so far (AI-06, 2026-12-05)

| # | Status | Evidence |
|---|---|---|
| H1 | **Gap confirmed; rejected as the cause** | Driver shifts are missing from `Toolbox.context` (3 cases send an identical prompt). But 8 cases returned identical actions although their prompts are not all the same, and `demo` answered differently from the two cases sharing its prompt. |
| H2 | Untested | Needs the search-guided arm (AI-07). |
| H3 | Trigger confirmed, effect untested | No revision ran in 14/14 cases because every AI plan was feasible. Whether feedback helps needs the revision arm. |
| H4 | Untested | Needs a native function-calling arm. |

**Plateau explained** (run `bench/results/20261205T163043Z.json`, `gemini-3.1-flash-lite`, one run per case):

- 13 of 14 cases moved SH-21, SH-22 and SH-23 from L-12 to L-14. No plan in any case held L-30, the onward leg SH-21 needs. 11 cases scored EUR 3,075.
- Diagnostic, not an AI result: the engine re-evaluated the three transfers plus a hold on L-30. In all 8 cases that returned exactly those transfers, a 10 min hold gives EUR 75 and no critical breach; 5 min stays at EUR 3,075.
- With `heldout_slow_transfer`, holds up to 15 min do not help.
- The prompt already states the connection rule, so stating it is not enough for this model in this run. Whether engine feedback fixes it (H3) is untested.
- The held-out cases have now been inspected. AI-07 and AI-08 need new ones.

`bench/run.py` stores each AI plan, prompt and raw reply. The prompt was not changed.

---

## (c) Search-guided Gemini revision (design)

```
1. pool = search(snapshot, incident, budget_search)          # deterministic, always runs
2. ctx  = top_k(pool) with ScenarioMetricsV2, binding constraint ids, unexplored action types
3. for round in 1..2:                                          # at most 2 rounds
      ideas = gemini(ctx, tools)   → ≤ 3 typed RecoveryPlan, each NOT in top-k signatures,
                                     each with a rationale naming the constraint it targets
      valid = pydantic_validate(ideas)                         # reject, never repair silently
      eval  = engine.evaluate(each valid idea)                 # same snapshot, same objective
      pool += eval
      seeds = best LLM plans in eval
      pool += beam_round(seeds, budget_round)                  # one warm-started beam round
      stop if budget spent or no LLM plan entered top-k
4. rank(pool) deterministically; report which source produced the recommendation
```

**Baseline retention (invariant).** The best deterministic plan, and every eligible deterministic
candidate, stays in the pool regardless of AI quota, errors or timeouts. The AI can only *add*
candidates. If the provider is unavailable or the output is invalid, the run completes with the
deterministic pool and is labelled as a fallback. Test: with a FakeLLM that returns nonsense, the
recommendation is byte-identical to a deterministic run.

**Typed read-only tools.** Bound to one tenant's snapshot (`TenantContext`), no write tools, no
network, SQL, shell or code execution.

| Tool | Returns | Budget |
|---|---|---|
| `evaluate(plan)` | `ScenarioMetricsV2` + violations for a typed `RecoveryPlan` | counted against the run's evaluation budget |
| `options_for_leg(leg_id)` | eligible vehicles/drivers with reasons | count-limited per round |
| `alternatives(shipment_id)` | alternative legs | count-limited per round |

Per-run limits: LLM calls (`TRACE_MAX_LLM_CALLS`), tokens, evaluations, wall-time timeout, plus
the persisted daily cap. Every call records model id, prompt version, tool calls and the raw typed
output, so a retry resumes instead of paying twice.

**Grounded explanations.** Every narrative claim (explainer, why-not, vulnerability narrative)
must cite evidence ids or scenario ids from engine output. A deterministic checker verifies that
every cited id exists in the referenced scenario and that every number in the text equals a
computed metric; text that fails is replaced by the template explanation and the failure is
counted. Grounding pass rate is a reported metric.

**Intake v2.** Keep the regex parser as the no-key baseline; measure Gemini intake separately on a
larger labelled synthetic set (entity resolution, missing fields, ambiguous vehicles), producing
`IncidentDraft` or `ClarificationRequest`.

---

## (d) Benchmark matrix

**Arms.** Each arm is run at the **same simulation-evaluation budget** B (several values of B,
e.g. a small and a large one), with LLM evaluations counted against B.

| Arm | Description |
|---|---|
| search-only | bounded beam search, budget B |
| search+expanded | wider beam / deeper search, budget B |
| LLM-only | LLM proposals evaluated, no search, budget B |
| LLM+revision | LLM-only plus feedback on infeasible **or** dominated plans, ≤ 2 rounds |
| search-guided LLM | design in (c) |

Plus no action and greedy as reference rows.

**Cases.** A tuning set and a **new held-out set** frozen and committed (hash recorded) before any
tuning; at least one larger synthetic world, not only `demo_mini` variants; the exhaustive
certificate world as a small reference where the true best within the action space is known.

**Repeats.** Deterministic arms run once per case (they are deterministic; this is verified, not
assumed). LLM arms run several repeats per case on a fixed model id and date, with the
sampling settings recorded; report mean, spread and worst repeat. Number of repeats is fixed in the
pre-registration and limited by the free-tier quota.

**Metrics per case and arm.** Objective €; critical breaches; regret vs best known plan for the
case (best across all arms and the certificate, when available); evaluations used; LLM calls,
input/output tokens; wall-time latency; validation failures; fallback count; plans stored.

**Rules.** Raw per-case JSON is published, including losses. Results come only from the real
engine (`origin: ENGINE`) and live Gemini runs are labelled separately from FakeLLM or replay.

---

## (e) Experimental promotion gate

Pre-registered in `docs/decisions.md` **before** the held-out run: the threshold share s, the
budgets B and the number of repeats.

The search-guided AI arm becomes **enabled by default** only if, on the held-out cases, at equal
budget:

1. it beats or ties search-only in at least share s of cases, **and**
2. total critical breaches do not increase in any case, **and**
3. baseline retention holds in every run (the recommendation is never worse than search-only), and
4. its cost (calls, tokens, latency) fits the free-tier limits.

Otherwise the AI stays in intake, grounded explanation and operator dialogue, where its value does
not depend on beating search, and the README says so. The gate is re-run whenever the model,
prompt version or search changes.

---

## (f) Data protection

- Runtime AI is **Gemini free tier only**, with **synthetic data only**. Free-tier content may be
  used by the provider to improve its services and reviewed by humans, so real customer data must
  never be sent on the free tier.
- No billing, no paid provider, no rotating keys or projects to evade quota (`CLAUDE.md` §5).
- Tests and CI use FakeLLM and never need a key.
- **Deterministic mode is the complete product**: every workflow in `FEATURE_SPECS.md` works with
  the LLM disabled. Any future use with real customer data requires a separate team decision on a
  data-protected provider tier and a privacy review; that decision has not been made.
