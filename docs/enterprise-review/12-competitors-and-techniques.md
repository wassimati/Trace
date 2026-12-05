# 12 — Part XI: competitors and techniques (verified vs assumed)

Evidence labels: **[doc]** a statement on an official vendor page, doc or paper, cited in
`sources/` (this is the vendor's own claim, not independently tested); **[lit]** a
peer-reviewed or standard reference; **[assumption]** this review's reasoning.

## 1. Competitive landscape

| Category | Vendors | What they claim | Overlap with TRACE |
|---|---|---|---|
| Visibility + exception agents | project44 (AI Disruption Navigator), FourKites (Loft: agents that "don't alert, they act"), Shippeo (risk and exception management) [doc] | Detection, ETA prediction, automated follow-up (e.g. rebooking appointments) | They **detect and act on single exceptions**. No public claim of simulating and comparing network recovery options before committing [doc, absence ≠ proof] |
| Strategic network planning / what-if | Oracle OTM network modelling ("a simulation not an optimization"; changes "are not made automatically"), Kinaxis, o9, anyLogistix (risk analysis, TTR/TTS) [doc] | Offline scenario planning, supply-chain level | Similar *method*, different timescale (weeks vs minutes) and granularity |
| Dispatch / routing optimisation | Descartes, Wise Systems (dispatcher approves suggested changes), Routific, Optym (LoadAI dispatch; "stress-test your network" marked Coming Soon) [doc] | Re-optimise one fleet's routes intra-day | Closest to "recovery", but route-level, not cascade-level across cross-dock connections |
| Telematics | Samsara, Webfleet, Geotab [doc] | Positions, driving time, dispatch messaging | **Data sources and channels for TRACE**, not competitors |
| Airline/rail recovery | Sabre disruption tooling [doc]; airline recovery literature (Clausen et al. 2010; Kohl et al. 2007) [lit] | Mature in aviation | The **proof** that this product category exists and pays in another mode [assumption about transferability] |

**Positioning gap [assumption, supported by the [doc] rows above]:** same-day, network-level
cascade simulation for road freight hubs, with verified and explained recovery options and EU
driving-time awareness. The largest threat is visibility platforms adding simulation. The
defence is depth on recovery rather than breadth on visibility, and being the layer that plugs
into those platforms.

## 2. Techniques — what to use and on what evidence

| Technique | Use in TRACE | Evidence |
|---|---|---|
| Discrete-event temporal simulation | Core (exists) | [lit] standard; verified here by the golden oracle |
| Vehicle rescheduling problem | Formal framing of the breakdown recovery | Li, Mirchandani & Borenstein, *Networks* 2007 [lit] |
| Bounded beam search + exact check on small instances | Recovery search (exists); certificate on the demo world (07 #6) | [assumption]: standard practice |
| CP-SAT / MILP (OR-Tools) as an additional *proposer* | Large networks, later | [assumption]: the simulator stays the judge to avoid two sources of truth |
| N-1 / N-k contingency analysis | Vulnerability scan | NERC TPL-001; Kim, Chen & Linderman 2015 (structure ≠ impact) [lit] |
| Time-to-survive / time-to-recover | Scan metrics | Simchi-Levi, Schmidt & Wei, HBR 2014 [lit] |
| Minimax regret, robust optimisation | Robust grid | Savage 1951; Bertsimas & Sim 2004 [lit] |
| Slack as a robustness proxy | Tie-breaking (hold-10 vs hold-15) | Lan, Clarke & Barnhart 2006 [lit] |
| Pareto / lexicographic selection | Multi-objective view | Ehrgott, *Multicriteria Optimization* [lit; URL not re-checked] |
| Counterfactual and contrastive explanations | Why-not, attribution | Wachter et al. 2017; Miller 2019 [lit] |
| Simple Temporal Networks | **Not adopted**: slack is computed from simulator output instead (a second model would be a second source of truth) | Dechter, Meiri & Pearl 1991 [lit] |
| LLM generator + external verifier | AI layer | Kambhampati et al., ICML 2024 [lit] |
| Fixed-route refuelling | Optional advisor | Lin, Gertsch & Russell 2007 [lit] |
| Event sourcing (decisions only) + content hashing | Ledger and replay | Fowler [doc; URL not re-checked] |

## 3. Claims TRACE can and cannot make

| Can claim (with evidence) | Cannot claim |
|---|---|
| "Deterministic, reproducible simulation verified against independent hand calculations" | "Optimal" (the search is bounded; expanded search beat it in 2/14 cases) |
| "Every AI proposal is verified by the engine before it can be recommended" | "AI finds better recoveries" (contradicted by the benchmark) |
| "Results on synthetic data" | Real-world savings, market size, "first" |
| "N-1 scan shows which single failure costs most after recovery" (once built) | "Digital twin" (no live synchronisation yet) |
