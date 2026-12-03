# decision

Owner: **Aya 1** · Ticket(s): FE-05 · Status: **in review**

Proof card (`ProofCard.tsx`, next to the Scenario Lab on `/workspace/:runId`). Read-only in P0.

- Shows the scenario selected in the Lab, the recommended one by default.
- Verdict and rank, source and origin; the recommendation `headline` (recommended plan only).
- Outcome: total cost, cost vs no action, critical breaches, goal achieved. Infeasible plans show
  the exact rejection reason and no cost.
- Ordered actions in plain words and the proposer's `rationale`, from `ScenarioDetail.plan`.
- Constraints: `result.violations` (code, offending action, message), else the hard-violation count.
- Evidence ids: `recommendation.evidence_ids` (recommended plan) plus `result.evidence_ids`.
- Assumptions: `recommendation.assumptions` (recommended plan only).
- Never "optimal": "Best of the N scenarios compared by the engine, not proven best overall."
