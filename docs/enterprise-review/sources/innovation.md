# Innovation research: approaches for cascading disruption recovery (cross-dock)

Scope: an engine with a deterministic discrete-event simulator, a NetworkX dependency graph, bounded search over three typed recovery actions, one EUR objective, an LLM that only proposes plans the engine checks, and causal evidence chains. One synthetic world (~13 nodes), one incident type (vehicle breakdown). About 2.5 days and 4 developers remain.

Sources were checked through web search on 2026-12-04. Vendor capability statements come from vendor pages and are marketing claims; none were independently verified.

Feasibility key: **S** = under half a day, mostly reuses the simulator; **M** = about 1 developer-day; **L** = more than 1.5 developer-days or risky.

---

## 1. N-1 / N-k contingency analysis as failure injection, leading to a vulnerability ranking

**What it solves.** Power-grid planners check that the system survives the loss of any single element (N-1) and some multi-element events. NERC TPL-001 sets this out in contingency categories (P0 to P7; single-element losses are the N-1 core). Applied to TRACE, the engine would knock out each vehicle, driver and leg in turn (and selected pairs for N-2), run recovery search, and rank resources by their *post-recovery* EUR loss. The question it answers is "which single failure hurts most, even after we respond?"

**Engineering value for TRACE.** High, and it reuses everything already built: the simulator, the incident injection and the search. It turns one incident into a systematic sweep. It also shows the difference between **structural centrality** (betweenness or degree in the NetworkX graph) and **operational impact** (EUR loss after recovery, which depends on deadlines, slack, the 20-minute cutoff and available spare capacity). Kim, Chen & Linderman (2015) show empirically that node or arc failures do not necessarily become network-level disruptions. That is the argument for ranking by simulated impact rather than by graph metrics alone. A scatter of "centrality vs simulated loss", with outliers labelled, makes a strong demo visual.

Simchi-Levi's Risk Exposure Index (REI) and its time-to-survive (TTS) and time-to-recover (TTR) metrics are the supply-chain analogue. For each node, compare how long the network can keep serving demand (TTS) with how long the node needs to recover (TTR), and estimate the impact if it is down for TTR. Ford used this approach. A TRACE version is "maximum repair duration before EUR loss exceeds X" per resource (see idea C below).

**Commercial comparables.** anyLogistix has a "Risk Analysis" multi-iteration experiment and promotes TTR and TTS ([help](https://anylogistix.help/examples/sim-risk-analysis.html), [product page](https://www.anylogistix.com/supply-chain-risk-assesment/)). Palantir markets supply chain risk/resilience tooling ([one-pager](https://www.palantir.com/assets/xrfr7uokpv1b/5fyrfyRAFBtNSIBSWGc9xI/0741a1e422a8cacf1676dde769fb7102/One-Pager_-_Supply_Chain_Risk_Resilience.pdf)). These tools work at network-design or tier-n supplier level. The gap TRACE can claim is narrow: we found no public evidence of these tools ranking vulnerability *after an automated operational recovery plan* at leg/driver/transfer granularity. Do not turn that into a "nobody does this" claim.

**Differentiation.** "Vulnerability after best bounded recovery, not before" plus centrality-vs-impact disagreement.

**Feasibility: S to M.** N-1 over about 10 to 30 resources means 10 to 30 search runs. That is fine if one search takes seconds. Cap N-2 to the top-k pairs from the N-1 ranking.

**Citations**
- NERC, TPL-001-5.1 Transmission System Planning Performance Requirements: https://www.nerc.com/pa/Stand/Reliability%20Standards/TPL-001-5.1.pdf
- Simchi-Levi, Schmidt & Wei, "From Superstorms to Factory Fires", HBR Jan-Feb 2014: https://dsl.mit.edu/biblio/superstorms-factory-fires-managing-unpredictable-supply-chain-disruptions ; the Ford application in Interfaces (2015): https://pubsonline.informs.org/stoken/default+domain/IAC-DISRUPTIONS/full/10.1287/inte.2015.0804 ; TTR/TTS summary: https://news.mit.edu/2022/companies-use-mit-research-identify-respond-supply-chain-risks-0615
- Kim, Chen & Linderman, "Supply network disruption and resilience: A network structural perspective", J. Operations Management 33-34 (2015) 43-59, doi:10.1016/j.jom.2014.10.006: https://pure.psu.edu/en/publications/supply-network-disruption-and-resilience-a-network-structural-per/

---

## 2. Robust optimization, scenario stress tests, minimax regret, sensitivity analysis

**What it solves.** The best plan for a 90-minute repair may be poor if the repair takes 150 minutes. Robust approaches choose a plan that performs acceptably across a set of scenarios. Two classic criteria are minimax cost (Wald) and minimax regret (Savage 1951), where regret = plan cost minus the best cost achievable in that scenario. Bertsimas & Sim's "price of robustness" makes the trade-off explicit: how much nominal cost you give up to protect against deviations. Kouvelis & Yu develop robust discrete optimization, including min-max regret, for operations problems.

**Engineering value.** High, and cheap with a deterministic engine. Evaluate the top-k candidate plans across a small, explicit grid (for example repair duration ∈ {60, 90, 120, 180} min × dock delay ∈ {0, 15} min = 8 scenarios). The output is a plan × scenario cost matrix, from which you compute expected cost (uniform weights, labelled as such), worst case and max regret. The UI can show "Plan A is cheapest nominally; Plan B has the lowest maximum regret."

**When a small deterministic grid beats Monte Carlo.** (a) There are only a few uncertain parameters, so a grid covers the space exactly. (b) There is no empirical distribution, so Monte Carlo would only dress up invented probabilities. (c) Results are reproducible and auditable: each cell is one replayable run. (d) Threshold effects such as the 20-minute cutoff are discontinuous; a grid plus bisection (idea C) locates them precisely, while sampling blurs them. Monte Carlo pays off when there are many uncertain inputs with defensible distributions; Saltelli et al. treat variance-based global sensitivity analysis for that case. TRACE has neither.

**Commercial comparables.** Kinaxis Maestro promotes concurrent planning with "what-if" scenarios ([kinaxis.com](https://www.kinaxis.com/)). o9 ([o9solutions.com](https://o9solutions.com/)) and Blue Yonder ([blueyonder.com](https://blueyonder.com/)) market scenario planning. anyLogistix runs simulation experiments. These products mostly compare *user-defined* scenarios. Automatically computing a minimax-regret recommendation across a scenario grid for a single operational recovery decision is less commonly advertised. That is a plausible differentiator, but it is not proven to be unique.

**Feasibility: S.** It is mostly a loop plus a matrix view. Risk: compute time is candidates × scenarios. Keep k ≤ 5 and scenarios ≤ 12.

**Citations**
- Savage, "The theory of statistical decision", JASA 46 (1951) 55-67 (reference context: https://en.wikipedia.org/wiki/Leonard_Jimmie_Savage)
- Bertsimas & Sim, "The Price of Robustness", Operations Research 52(1) (2004) 35-53: https://www.mit.edu/~dbertsim/papers/Robust%20Optimization/The%20price%20of%20Robustness.pdf
- Kouvelis & Yu, Robust Discrete Optimization and Its Applications, Springer 1997: https://link.springer.com/978-1-4419-4764-2 ; Saltelli et al., Global Sensitivity Analysis: The Primer, Wiley 2008: https://en.wikipedia.org/wiki/Global_Sensitivity_Analysis._The_Primer

---

## 3. Multi-objective / Pareto selection, lexicographic ties, slack as a robustness proxy

**What it solves.** A single EUR objective hides trade-offs: €400 of action cost vs. two shipments 15 minutes late vs. one unfulfilled shipment. Pareto filtering shows the non-dominated plans on (action cost, total lateness minutes, unfulfilled count, min slack). Lexicographic ordering (for example unfulfilled count first, then EUR, then number of actions, then a stable plan hash) gives deterministic tie-breaking. That matters for reproducibility and golden tests.

**Slack as robustness.** In robust airline scheduling, the extra time between connections, and how it is distributed, absorbs delay propagation. Lan, Clarke & Barnhart (2006) re-time flights and re-route aircraft to reduce passenger disruptions, and slack-based metrics are a common proxy for robustness. TRACE can compute **minimum transfer slack** (time to the 20-minute cutoff) and **minimum deadline slack** per plan from simulator output. Both are cheap secondary criteria and explain *why* a plan is fragile. Clausen et al. (2010) also treat robustness as the proactive complement to disruption management.

**Engineering value.** Medium to high. Lexicographic tie-breaking is near-mandatory for determinism. A Pareto view helps a human dispatcher who does not trust a single EUR number built from synthetic penalty weights.

**Commercial comparables.** Airline operations-control tools (Sabre's disruption tooling, e.g. Recovery Manager Ops, now positioned under its disruption-management suite: https://sabre.com/?p=27028) optimize recovery cost over flights and crew. Optym's LTL suite (https://www.optym.com/ltl ; LiveHaul https://www.optym.com/ltl/livehaul) rebuilds loads and re-dispatches. We found no public details on whether they expose Pareto fronts, so do not claim either way.

**Feasibility: S** for lexicographic ordering and slack metrics; **S to M** for a Pareto table (computing the non-dominated set over ≤50 candidates is trivial). Avoid weighted-sum tuning UIs.

**Citations**
- Kohl, Larsen, Larsen, Ross & Tiourine, "Airline disruption management—Perspectives, experiences and outlook", J. Air Transport Management 13(3) (2007) 149-162: https://ideas.repec.org/a/eee/jaitra/v13y2007i3p149-162.html
- Lan, Clarke & Barnhart, "Planning for robust airline operations...", Transportation Science 40(1) (2006) 15-28: https://dspace.mit.edu/handle/1721.1/17568
- Ehrgott, Multicriteria Optimization (Springer, 2nd ed. 2005), the standard textbook for Pareto/lexicographic definitions (cited from knowledge; the URL was not verified in this session).

---

## 4. LLM self-critique and verifier loops (Reflexion, Self-Refine, CRITIC, LLM-Modulo)

**What it solves.** LLM-proposed plans are often infeasible or suboptimal. Verifier loops feed back an error signal and ask for a revision.

**What the literature says.**
- Self-Refine (Madaan et al., 2023) and Reflexion (Shinn et al., NeurIPS 2023) use self-generated or environment feedback stored as text.
- Huang et al. (ICLR 2024) find that LLMs struggle to self-correct reasoning *without external feedback*, and performance sometimes degrades.
- Valmeekam, Marquez & Kambhampati (2023) and Stechly, Valmeekam & Kambhampati (2024) find LLM self-verification unreliable on planning tasks, and that external sound verifiers help.
- CRITIC (Gou et al., ICLR 2024) improves results by critiquing with *tools* (search, code interpreter).
- Kambhampati et al.'s LLM-Modulo position paper (ICML 2024) argues LLMs should act as candidate generators and approximate knowledge sources inside a loop with *external sound critics*.

**Answer for TRACE: an external sound verifier is better than a second LLM critic.** TRACE already is an LLM-Modulo architecture: typed `RecoveryPlan` → schema validation → deterministic engine evaluation. The cheap, credible addition is a **bounded back-prompt loop**: on rejection, return structured critiques (violated constraint, offending action index, EUR delta versus the search baseline) and allow at most N=2 retries under the existing call cap. Report the measured acceptance rate and gap to search **only from real runs**. A second LLM "critic" adds cost, quota pressure and unsound judgments, and the cited evidence argues against it.

**Commercial comparables.** project44 markets AI agents for exceptions with customer-defined approval structures (https://project44.com/ai-agent-orchestration/). Palantir AIP is described as pairing optimization with human review. FourKites markets predictive intelligence (https://fourkites.com/). We found no public evidence about whether their LLM outputs are verified by a deterministic simulator before recommendation.

**Differentiation.** "The LLM never decides; the engine verifies every proposal and shows the verdict" is a clear, honest story that the literature supports.

**Feasibility: S to M** if the agent already returns typed plans. The main work is structured rejection messages and a retry counter. Tests use FakeLLM.

**Citations**
- Kambhampati et al., "LLMs Can't Plan, But Can Help Planning in LLM-Modulo Frameworks", ICML 2024: https://arxiv.org/abs/2402.01817
- Huang et al., "Large Language Models Cannot Self-Correct Reasoning Yet", ICLR 2024: https://arxiv.org/abs/2310.01798 ; Stechly et al., "On the Self-Verification Limitations of LLMs on Reasoning and Planning Tasks": https://arxiv.org/abs/2402.08115
- Gou et al., CRITIC: https://arxiv.org/abs/2305.11738 ; Shinn et al., Reflexion: https://arxiv.org/abs/2303.11366 ; Madaan et al., Self-Refine: https://arxiv.org/abs/2303.17651

---

## 5. Counterfactual, contrastive and attribution explanations

**What it solves.** Operators ask "why this plan?" and "why not hold the departure instead?"
- **Counterfactual** (Wachter et al. 2017): the smallest change to the world that flips the outcome, e.g. "if the repair took ≤ 70 min, no action would be needed".
- **Contrastive** (Miller 2019): explain A *relative to* the alternative B the user has in mind. XAIP (Fox, Long & Magazzeni 2017) frames this as "Why didn't you do something else?". The standard technique is to re-plan with the user's alternative imposed and compare the costs.
- **Minimal intervention / minimal hitting sets** (Reiter's diagnosis theory): find the smallest set of actions that removes all violations.
- **Shapley value of plan actions**: the average marginal EUR contribution of each action over all subsets.

**Engineering value and feasibility.**
- *Contrastive "why not B"*: **S** and high value. Force the user's alternative (or the best plan without action X) and run the engine. Show the per-component EUR diff and the first diverging event in the evidence chain.
- *Leave-one-out ablation* (remove each action, re-simulate): **S**, n runs.
- *Exact Shapley*: needs 2^n subset evaluations. For n ≤ 6 actions that is ≤ 64 deterministic runs, which is feasible if one simulation takes milliseconds to tens of ms. Caveats: subsets can be operationally incoherent (a transfer without the reassignment it depends on), and attributions to interacting actions confuse people. Present it as "average marginal contribution under our simulator", or prefer ablation.
- *Minimal hitting set*: with n ≤ 6, brute-force enumeration by subset size is trivial. Interesting, but it overlaps with what the search already does.
- *Counterfactual on world parameters*: the same machinery as the bisection idea (C).

**Commercial comparables.** Kinaxis markets "consequence analysis" alongside what-if planning (https://www.kinaxis.com/). We found no public evidence of per-action attribution or contrastive plan explanations in the logistics products surveyed.

**Citations**
- Wachter, Mittelstadt & Russell, "Counterfactual Explanations without Opening the Black Box", Harvard JOLT 31(2), 2017: https://arxiv.org/abs/1711.00399
- Miller, "Explanation in artificial intelligence: Insights from the social sciences", Artificial Intelligence 267 (2019): https://arxiv.org/abs/1706.07269 ; Fox, Long & Magazzeni, "Explainable Planning" (2017): https://arxiv.org/abs/1709.10256
- Lundberg & Lee, "A Unified Approach to Interpreting Model Predictions" (SHAP), NeurIPS 2017: https://arxiv.org/abs/1705.07874 (Shapley 1953 is the original game-theory source; Reiter, "A theory of diagnosis from first principles", Artificial Intelligence 32 (1987), for hitting sets, cited from knowledge)

---

## 6. Disruption-management and recovery literature (positioning)

**What it gives.** Vocabulary and credibility, not code.
- Airline recovery (Clausen et al. 2010; Kohl et al. 2007) separates aircraft, crew and passenger recovery, solves them sequentially or in an integrated way, and stresses fast, near-optimal decisions in an operations control centre. TRACE's reassign/transfer/hold maps loosely onto aircraft swap, passenger reaccommodation and delay/hold decisions.
- The **Vehicle Rescheduling Problem** (Li, Mirchandani & Borenstein 2007) is exactly "a vehicle breaks down on a trip; reassign its remaining service", with deadhead costs. It is the closest formal ancestor of the breakdown incident.
- Cross-dock surveys (Boysen & Fliedner 2010; Van Belle et al. 2012) classify truck scheduling and door assignment. They show TRACE abstracts away doors and internal handling, which is worth stating as a limitation.

**Commercial comparables.** Sabre's airline recovery tools (Recovery Manager Ops; https://sabre.com/?p=27028) and Optym's LiveHaul/DriverPlan (https://www.optym.com/ltl). Recovery optimization is mature in airlines. TRACE's angle is lighter-weight, explainable recovery for regional cross-dock operations, not new optimization science.

**Feasibility: S** (cite in README/pitch; map terms).

**Citations**
- Clausen, Larsen, Larsen & Rezanova, "Disruption management in the airline industry—Concepts, models and methods", Computers & OR 37(5) (2010) 809-821, doi:10.1016/j.cor.2009.03.027: https://orbit.dtu.dk/en/publications/disruption-management-in-the-airline-industry-concepts-models-and/
- Li, Mirchandani & Borenstein, "The vehicle rescheduling problem: Model and algorithms", Networks 50(3) (2007) 211-229: https://dblp.uni-trier.de/rec/journals/networks/LiMB07.html
- Boysen & Fliedner, "Cross dock scheduling: Classification, literature review and research agenda", Omega 38(6) (2010): https://econpapers.repec.org/RePEc:eee:jomega:v:38:y:2010:i:6:p:413-422 ; Van Belle et al., "Cross-docking: State of the art", Omega 40(6) (2012): https://ideas.repec.org/a/eee/jomega/v40y2012i6p827-846.html

---

## 7. Digital twin, decision audit and reproducibility

**What it solves.** Ivanov & Dolgui define a digital supply chain twin as a model representing network states in (near) real time, used for disruption and resilience management. Strictly, TRACE is a **simulation model of a synthetic network**, not a twin: there is no live data feed. Calling it a "digital twin" overstates it. "Twin-ready simulation core" is the honest phrasing at most.

**Audit and reproducibility (high value, cheap).**
- **Content hashing**: SHA-256 over canonical JSON (sorted keys, fixed float formatting) of world + incident + plan + engine version + seed gives a `run_id`/fingerprint. The same inputs always give the same hash and the same result. Display the hash and let a "replay" button re-run and compare.
- **Event sourcing** (Fowler): store the simulator's event log as the source of truth. Any KPI is a fold over events, and the evidence chains already reference events.
- **Simple integrity**: a hash chain over the decision log, where each record includes the previous record's hash. This makes accidental edits detectable. It is **not** tamper-proof against someone who controls the store, so don't say "blockchain" or "immutable".

**Commercial comparables.** Palantir Foundry emphasizes lineage and audit in its platform materials ([Foundry for Supply Chain](https://www.palantir.com/assets/xrfr7uokpv1b/1Ck5r0fJHcYaZSgV21tcXi/2fd9e681ed0641c134c4f9c99be93555/Palantir_Foundry_for_Supply_Chain_2022.pdf)). anyLogistix and Kinaxis market twin/what-if capabilities.

**Feasibility: S.** Mostly canonical serialization plus one hash field plus a replay endpoint test ("same input → byte-identical output") in CI. This is also the strongest honesty mechanism for golden files.

**Citations**
- Ivanov & Dolgui, "A digital supply chain twin for managing the disruption risks and resilience in the era of Industry 4.0", Production Planning & Control 32(9) (2021; online 2020) 775-788: https://cir.nii.ac.jp/crid/1360299148001251456
- Fowler, "Event Sourcing": https://martinfowler.com/eaaDev/EventSourcing.html (well-known reference; the URL was not re-fetched in this session)

---

## 8. Simple Temporal Networks (STN) and CPM slack

**What it solves.** Dechter, Meiri & Pearl (1991) model time points with interval constraints. An STN is consistent iff its distance graph has no negative cycle, checkable with Floyd-Warshall or Bellman-Ford. Shortest paths also give earliest and latest times, i.e. **slack**, the same quantity as CPM float.

**Does it add value over the simulator?** Partially.
- The simulator already *executes* a fixed plan and reveals violations. An STN adds **flexibility information**: how much each event can move before some constraint breaks, without re-simulating.
- It also gives a sound "infeasible because of this cycle of constraints" explanation (a negative cycle is a minimal conflicting constraint set), which fits the evidence chains well.
- Cost: you must compile legs, transfers (20-min cutoff), deadlines and driver availability into STN edges, and keep that compilation consistent with the simulator's semantics. If the two disagree, you have two sources of truth. Holds and resource contention (one driver, one vehicle) are disjunctive, so they fall outside pure STNs once you go beyond a fixed plan.

**Recommendation.** Do not build a full STN layer in 2.5 days. Compute **CPM-style slack directly from simulator output** (latest feasible time minus actual time along each shipment's leg/transfer chain). That gets about 80% of the value (fragility, critical chain highlighting) for about 10% of the effort. NetworkX already offers `bellman_ford` and `negative_edge_cycle`, so a small STN cross-check on a single plan is possible later as an independent verifier for golden tests.

**Feasibility.** Slack from simulator: **S**. STN cross-check: **M to L**.

**Citations**
- Dechter, Meiri & Pearl, "Temporal constraint networks", Artificial Intelligence 49 (1991) 61-95, doi:10.1016/0004-3702(91)90006-6: https://ftp.cs.ucla.edu/pub/stat_ser/r113-L-reprint.pdf
- Kelley & Walker (1959), "Critical-path planning and scheduling", for CPM (cited from knowledge; URL not verified)

---

## Additional ideas (credible, with critique)

**A. Second-disruption adaptive re-planning.** Inject a second incident (e.g. a driver delay at t+40) after Plan A starts executing. Then re-plan from the *current simulated state*, with already-executed actions frozen. *Value:* high; it shows "cascading" literally and tests whether the engine supports state snapshots. *Critique:* it needs a mid-run state cut and freezing semantics. If the simulator only runs from t0, this is M to L. Do it only if snapshotting is nearly free.

**B. Incremental re-simulation.** Re-simulate only events downstream of the changed node in the dependency graph. *Critique:* with ~13 nodes a full re-run is already cheap. This is premature optimization with a real risk of divergence bugs. **Skip**, but mention it as a scaling path.

**C. Safety envelope by bisection.** For each candidate plan, bisect the repair duration (or dock delay) to find the maximum value for which the plan keeps zero unfulfilled shipments, or keeps EUR ≤ budget. That gives "Plan B tolerates repair up to 137 min; Plan A only up to 96". *Value:* high, intuitive, deterministic. It is the operational analogue of TTS. *Critique:* bisection assumes the property is monotone in the parameter. The 20-minute cutoff can create non-monotone jumps, so check monotonicity on a coarse grid first and report the grid if it isn't monotone. **S.**

**D. Automated stress-test generation for golden/regression tests.** Generate world perturbations (shifted deadlines, removed spare driver) and assert invariants: no negative slack is reported as on-time, applying an empty plan equals the baseline, determinism (same hash), and a plan cost never below a hand-computed lower bound. *Value:* robustness and CI credibility. *Critique:* the expected values must not come from the engine under test (project rule). Use invariants and properties, not engine-generated numbers. **S to M** (Hypothesis-style property tests).

**E. Human-vs-AI plan comparison.** Let the user compose a plan from typed actions in the UI. The engine scores it next to the search plan and the LLM plan, with a contrastive diff (section 5). *Value:* high demo value; it respects "LLM proposes, engine judges". *Critique:* UI work falls on frontend owners. Keep the action picker minimal. **M.**

**F. Scenario clustering / "plan regimes".** Over the stress grid (section 2), group scenarios by which plan is optimal, giving "Plan A wins for repair < 100 min, Plan B beyond". *Value:* compresses the regret matrix into one sentence. *Critique:* with ≤12 scenarios, "clustering" is just a group-by on argmin. Call it that, not ML clustering. **S.**

**G. Search quality certificate.** Report what the bounded search covered: candidates generated, pruned, evaluated, depth limit, and a gap to a simple lower bound if one exists. *Value:* honesty and trust. *Critique:* without an exact solver the "gap" may be loose. Still better than silence. **S.**

**H. Exact optimum on the toy world as a check.** For ~13 nodes and 3 action types, brute-force all plans up to depth 2 or 3 offline, to confirm whether the bounded search found the optimum *in this instance*. *Value:* lets you truthfully say "matches exhaustive search on the demo world". *Critique:* the claim holds only for that world and depth. **S to M**, depending on branching.

## Ideas to reject

1. **Reinforcement learning or GNN policy for recovery.** There is one synthetic world, no training distribution and 2.5 days. Any learned policy would be overfit and unverifiable, and would undercut the deterministic, auditable story.
2. **Monte Carlo with "realistic" breakdown probabilities.** There is no real data, so the probabilities would be invented, and outputs like "92% on-time probability" are fabricated precision. Use the explicit scenario grid instead (section 2).
3. **Second LLM as critic/judge of plans.** The evidence cited in section 4 shows LLM self-verification on planning is unreliable. It adds quota use on a free tier and duplicates a sound verifier we already have.
4. **Blockchain or "immutable ledger" audit.** It is out of proportion to the need. A hash chain plus deterministic replay gives detectability without the overclaim.
5. **Live integration with real telematics/visibility APIs (project44/FourKites-style).** It needs commercial accounts, would conflict with the synthetic-data rule, and is not feasible in 2.5 days.
6. **Full MILP re-formulation (e.g. OR-Tools CP-SAT) replacing the search.** It is a second engine with different semantics and a high risk of disagreeing with the simulator. At most, use it later as an offline cross-check.

## Recommended shortlist for 2.5 days (by value/effort)

1. Lexicographic tie-break + slack metrics (S): needed for determinism anyway.
2. Content-hash fingerprint + replay determinism test (S).
3. Scenario grid + minimax-regret table + "plan regimes" (S).
4. Safety envelope by bisection (S), with a monotonicity check.
5. N-1 vulnerability ranking with centrality-vs-impact scatter (S to M).
6. Contrastive "why not B" + leave-one-out ablation (S); Shapley only if n ≤ 6 and time remains.
7. Structured rejection back-prompting for the LLM, max 2 retries, FakeLLM in tests (S to M).

## Claims to avoid

- "World first", "first ever", "no one else does this". Commercial tools (Kinaxis, anyLogistix, Sabre, Optym, Palantir, project44) cover adjacent ground, and we did not survey them exhaustively.
- "Optimal" or "globally optimal" plans. The search is bounded. Say "best found within bound X", or "matches exhaustive search on this demo world" only if idea H was actually run.
- Real-world probabilities, risk percentages or savings figures derived from synthetic data or penalty weights. EUR values are model costs under assumed weights.
- "Digital twin" without qualification. There is no live data link.
- "Robust" in the formal sense unless a stated criterion (minimax regret over a stated grid) was computed.
- "The AI decides" or "autonomous recovery". The LLM proposes, the engine verifies, a human chooses.
- Any LLM acceptance rate, latency or accuracy number not measured on real runs with `origin: ENGINE`.
- "Tamper-proof" or "immutable" for hash-chained logs.
- Shapley attributions as "causal contribution". They are averages over possibly incoherent action subsets under one model.
- Generalization to other incident types, networks or scale beyond what was actually run (one world, one incident type).
- Vendor-reported numbers (e.g. "40% lower disruption costs") quoted as facts. Attribute them to the vendor or leave them out.
