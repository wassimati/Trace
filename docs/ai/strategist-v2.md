# Strategist v2 (`strategist/2`): why the AI proposed weak plans, and what changed (D-92)

Owner of `app/agents/`: Soultane (review requested). Offline work only: no Gemini request was
made for this; the evidence is the recorded 2026-12-12 replies and the deterministic engine.

## Diagnosis (recorded live replies, T-07 demo, 2026-12-12)

- Best plan (search, EUR 65): transfer SH-21 L-12→L-14, give L-12 to T-05 with D-03, hold L-30
  by 10 minutes.
- strategist/1 (gemini-3.1-flash-lite) proposed the right **structure** (transfer, replace the
  truck, hold the onward leg) with the wrong vehicle (T-02/T-03) and holds of 20–60 minutes:
  workable at EUR 3,075 (V1 hybrid run), ranked 3rd. In AI-08 the AI-only plans were never
  best (EUR 160–3,185).

Causes, from the prompt and the loop (`app/agents/strategist.py`):

1. **Raw tables, no effects.** Every leg and shipment of the network, vehicle options and
   alternative legs, but not what any action does. The model has to simulate timing in its
   head; a free-tier flash model guesses.
2. **Invented parameters.** Hold minutes and vehicle choice are free values; "safe" guesses
   (long holds, the first truck listed) are expensive ones.
3. **Feasibility-only feedback.** The revision round runs only when *no* plan was workable and
   sends violation texts; a workable but expensive plan gets no feedback at all.
4. **No notion of the bottleneck.** Problems are listed per shipment; which leg or connection
   causes them is left to the model.

## Design

| Item asked for | strategist/2 |
|---|---|
| Better network context | evidence block: cost/late/missed without action, each problem shipment with its missed connection; no customer field |
| Bottleneck identification | the 3 legs where problems concentrate (missed connections, first legs of problem shipments) |
| Constraint-aware generation / structured tools | the model picks **menu ids**; the menu is the beam search's own action pool (`candidate_actions`), so every action is valid by construction; unknown ids are dropped |
| Causal evidence per action | each menu action evaluated **alone** by the engine: workable, cost change, late/missed change, first violation |
| Search-space reduction | at most 40 menu actions; ≤ 3 combinations of ≤ 4 ids per reply |
| Engine feedback after failed candidates, iterative refinement | every combination's engine result (cost, workable, violations) plus the best workable cost so far go back for one refinement round, workable or not |
| Improved prompt | states that effects do not add up (a costly transfer can enable a cheap short hold), prefers short holds and nearby vehicles when effects are similar |

Bounded: menu ≤ 40 evaluations (through the counted port), ≤ 2 model calls per analysis
(`TRACE_MAX_LLM_CALLS`), shared daily budget (D-90). The engine evaluates everything; the
model never states a cost.

Not done (honestly): the AI plans do not yet seed the beam search (the search runs first and
does not depend on the model; seeding is the next step, and would need its own evaluation).

## Offline evidence (no model, no request)

`tests/agents/test_strategist_v2.py`, real deterministic engine, demo T-07:

- the menu contains all three actions of the EUR 65 optimum (menu coverage);
- choosing those ids yields an engine-evaluated EUR 65 plan; an invented id is dropped;
- the refinement prompt carries engine results; with a cap of 1 call the refinement is
  skipped and round one is kept;
- the prompt carries evidence and bottlenecks and no customer field.

This shows the optimum is **reachable** by a correct choice; it does **not** show that the
model makes that choice. That is what AI-09 measures.

## Status

Opt-in: `TRACE_AI_STRATEGIST=strategist/2` (default `strategist/1`). V2 AI-assisted analyses
record `prompt_version`; replay re-runs either version from the stored replies. AI-08 stays on
strategist/1 with its conditions unchanged. Before strategist/2 is enabled by default it gets
its own pre-registered evaluation: [AI-09](AI-09-protocol.md).
