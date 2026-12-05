# 07 — Part VI: advanced intelligence modules

Sources: `sources/innovation.md` (citations inline there). Compute figures are from this
project's own measurements on the 13-node demo world only: ~1.3 ms per engine evaluation
in a tight loop (100 evaluations in 0.13 s, measured 2026-12-04); bounded search with 100
simulations ≈ 1.1 s and expanded search (≤1,000) ≈ 2 s inside the benchmark runner
(`bench/results`, 2026-12-04). **Real networks are 10–200× larger; nothing here is a
production-scale claim.**

## 1. Evaluation of the proposed modules

| Module | What it really is | Value | Reuses engine? | Verdict |
|---|---|---|---|---|
| **Vulnerability scan / N-1 analysis** | For each resource r (vehicle, driver, hub connection): inject failure → run impact → run recovery search → record *residual* cost after best recovery. Rank by residual cost, not by graph centrality (Kim, Chen & Linderman 2015 show structure ≠ impact). Power-grid N-1 (NERC TPL-001) is the analogy. | High: turns TRACE from reactive to preventive; a genuine "first screen" after import | 100 %: `impact` + `search_plans` in a loop | **Core.** N-2 only for selected pairs (combinatorial). Report "time-to-recover" style metrics (Simchi-Levi et al., HBR 2014) |
| **Robust optimisation / uncertainty** | Evaluate each candidate plan over a small **explicit scenario grid** (repair 30/90/180/unknown; travel +0/+15 %; transfer processing +10 min). Report worst case, regret (Savage minimax regret), and the "safety envelope" (largest repair time for which the plan still works, by bisection — check monotonicity first). | High for decisions under uncertainty; honest because scenarios are explicit | 100 % (snapshot overrides) | **Core.** Monte Carlo rejected until real distributions exist (no data → invented probabilities) |
| **Pareto / multi-objective** | Report cost, critical lateness, robustness margin, number of changes separately; show the non-dominated set of *evaluated* plans; lexicographic tie-breaks. | Medium-high: resolves hold-10 vs hold-15 (same € cost, 0 vs 5 min slack) and FX-06 (cheap but leaves a truck out of position) without hidden weights | 100 % (metrics exist) | **Core, small.** Never claim global Pareto optimality — the set is "of evaluated plans" |
| **Adaptive real-time recovery** | Re-plan when a second event arrives (ETA drift from telematics, second breakdown), starting from the current executing plan, penalising churn (number of changes vs the approved plan). | High in real operations; this is what disruption management actually is (Clausen et al. 2010; vehicle rescheduling, Li et al. 2007) | Mostly: needs "plan in execution" state + churn metric | **Phase 2** — requires live data and the approval loop |
| **Digital twin** | Industry term for a model continuously synchronised with operations (Ivanov & Dolgui 2021). TRACE has a *simulation model of a snapshot*. | Marketing value only until live sync exists | — | Use the term only after telemetry-driven snapshots exist; until then say "operational simulation" |

## 2. Additional innovations (12), assessed

| # | Idea | Why it matters | Feasibility | Verdict |
|---|---|---|---|---|
| 1 | **Contrastive "why not plan B"**: force B, re-simulate, diff the evidence chains | Answers the operator's real question; cheap (2 evaluations) | High | **Do** |
| 2 | **Action-removal attribution**: remove each action, re-simulate, report marginal effect ("the 10-min hold alone saves €3,000") | Explains compound plans; exact for ≤4 actions | High | **Do** (Shapley only for ≤6 actions, flag interactions) |
| 3 | **Minimal intervention search**: among plans within €X of the best, prefer fewest actions / least churn | Operators trust small changes | High (re-rank evaluated set) | **Do**, as a ranking view |
| 4 | **Safety envelope** per plan (max repair duration, max extra delay tolerated) | One number operators understand | High if monotone; verify | **Do** |
| 5 | **Operator plan check** ("my plan"): dispatcher composes actions in the UI, engine evaluates and compares with TRACE's | Proves TRACE is not scripted; human-in-the-loop | High (typed actions exist) | **Do** — strong demo |
| 6 | **Exhaustive-search certificate on small worlds**: enumerate all plans up to depth k to show the bounded search found the optimum *within that action space* | Credibility with technical judges; tests the search | Medium (state-space size) | Do for the demo world only; label scope |
| 7 | **Property-based stress-test generator** (Hypothesis): random valid worlds/incidents; check invariants (no plan better than its own lower bound, no-action ≥ 0, determinism, monotonicity in repair time) | Finds engine bugs without engine-generated goldens | High | **Do** (engineering credibility) |
| 8 | **Decision ledger**: hash-chained decisions (snapshot hash, plan, approver) | Tamper-*evident* audit, replay | High | Do in v1 product; avoid the word "tamper-proof" |
| 9 | **Outcome learning loop**: compare predicted vs actual arrival after execution; calibrate travel/processing times per lane | The only path to real accuracy claims | Needs live data | Phase 2–3 |
| 10 | **Incident triage from telemetry rules** (ETA drift > X, reefer temp out of range) → proposed incident, human confirms | Removes typing; makes TRACE proactive | Medium (needs telematics) | Phase 2 |
| 11 | **Search coverage report**: how many plans evaluated, what action types, what was pruned, budget used | Honest bounded search; judges value it | High | **Do** |
| 12 | **Scenario clustering of N-1 results** ("these 7 vehicle failures all break the 11:20 cut-off at hub South") | Turns a ranking into an insight about one fragile connection | Medium | Do after N-1 |
| 13 | **Cut-off sensitivity**: how much later could hub cut-off X be without breaking anything; which cut-off buys most resilience | Design-level advice (network planning) | Medium | Phase 2 |
| 14 | **LLM-generated scenario narratives for the vulnerability report**, grounded only in engine evidence ids | Makes the scan readable for managers | High; must cite evidence ids | Do, with the grounding check |

### Rejected (and why)
- **Reinforcement learning / GNN dispatch policies**: no training data, unverifiable, slow to build.
- **Monte Carlo with invented distributions**: produces fake probabilities.
- **LLM-as-judge for plan quality**: the engine is a sound judge; a second LLM opinion adds noise.
- **Blockchain audit**: a hash chain in Postgres gives the same evidence property.
- **MILP replacing search now**: valuable later for large networks (OR-Tools CP-SAT), but it
  duplicates the simulator's semantics — two sources of truth. Use a solver only as a
  *proposer* whose plans the simulator still verifies.
- **Live GPS map as differentiation**: commodity (03).

## 3. N-1 vulnerability scan — algorithm sketch

```
scan(snapshot, resources R, budget B_total):
  base = engine.impact(snapshot, NoIncident)
  for r in R (ordered by cheap screen: legs depending on r, critical consignments downstream):
      inc = Incident(failure of r at its first use, repair = scenario grid or "unknown")
      no_action = engine.impact(snapshot, inc)
      best, used = search_plans(engine, snapshot, inc, budget = B_total / |R|)
      record r: no_action.objective, best.objective (residual), recovery cost,
                critical breaches after recovery, binding constraint ids (from evidence)
  rank by residual objective, then critical breaches; cluster by binding constraint (idea 12)
```

Cost on the demo world: |R| ≈ 10 resources × ≤100 evaluations ≈ 1,000 evaluations ≈ 1–11 s
(by the two measurements above). For 200 vehicles: screen first (resources with no downstream
critical consignment are skipped), then parallelise per resource across worker processes —
the scan is embarrassingly parallel (relevant for 09).

## 4. Robust evaluation — algorithm sketch

```
grid = explicit list of named scenario overrides (documented, versioned)
for plan p in top-k candidates:
    for s in grid: cost[p][s] = engine.evaluate(snapshot ⊕ s, incident_s, p).objective
regret[p][s] = cost[p][s] - min_q cost[q][s]
report: worst-case cost, max regret, feasible-in-all, safety envelope (bisection on repair)
```
k = 5 plans × 8 scenarios = 40 evaluations — interactive speed.
