# scenarios

Owner: **Aya 1** · Ticket(s): FE-05 · Status: **in review**

Scenario Lab (`ScenarioLab.tsx`, bottom of `/workspace/:runId`): the no-action baseline and every
candidate side by side, from `RunView.baseline` / `candidates` / `recommendation`.

- Columns: baseline first (the reference), then feasible plans by the engine's `rank`, infeasible last.
- Rows: verdict, total cost (`objective_eur`), cost vs no action, then every `ScenarioMetrics` field
  and the plan's actions in plain words (lazily from `GET /runs/{id}/scenarios/{sid}`;
  "Actions not available" on `NOT_FOUND` / `NOT_IMPLEMENTED`).
- Verdicts: Recommended (`recommendation.scenario_id`), Baseline, "Feasible · ranked lower"
  (inferior), Infeasible (hard violation, with the exact `rejection_reason`).
- Infeasible plans show no cost and no metrics, as in the trace.
- The only derived number is the cost difference vs no action (`baseline.objective_eur -
  scenario.objective_eur`), never for infeasible plans.
- Selection is local to the workspace page for now; it moves to Aya 2's shared store
  (`web/src/state/workspace.ts`, VIS-02) once that exists.
