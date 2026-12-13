# D-94 — My Plan returns its comparison with the recommendation (AI-11)

Status: **proposed** (2026-12-12). Direction approved by Wassim; needs sign-off from Soultane
(AI-11 owner, `app/recovery/my_plan.py`) and Aya 1 (Decisions page, `DecisionAi.tsx`), and
Aya 2 as the frozen-contract reviewer (FREEZE.md). Implemented on #51 for review; nothing is
merged without those approvals.

## Why

AI-11 acceptance: "operator plan evaluated by the engine **and compared with the
recommendation**" (FEATURE_SPECS.md §170-173). `evaluate_my_plan` already computes a
`ContrastiveExplanation`, but `POST /analyses/{id}/my-plan` returned only the operator plan's
`ScenarioDetail` and dropped it (review H-1, `ai_api.py`). The UI therefore showed the operator's
figures without saying how they compare.

## Change (additive)

`POST /api/v2/orgs/{org_id}/analyses/{analysis_id}/my-plan` responds with **`MyPlanDetail`**:

```text
MyPlanDetail = ScenarioDetail (every field unchanged, same place)
             + comparison: ContrastiveExplanation   (required; existing frozen type)
             + matches_plan_id: EntityId | null     (the stored plan with the same actions)
```

* `ScenarioDetail` itself is **not** modified (frozen; `domain/v2/analysis.py` imports it, so a
  field on it would also be a circular import). `MyPlanDetail` extends it in
  `app/api/v2/schemas.py`: a client reading ScenarioDetail fields is unaffected.
* `comparison.chosen_plan_id` is the analysis's **stored** `recommended_plan_id` (review M-2:
  no longer recomputed by ranking); `alternative_plan_id` is the operator's plan.
  `provenance` is the analysis's (ENGINE, snapshot hash, engine version).
* Only the recommended plan and, when the actions match one, that stored plan are re-checked,
  not every plan of the analysis (review M-3: was N+2 engine runs per request).
* Actions that do not make a plan (NO_ACTION mixed with actions) answer 422 `INVALID_PLAN`
  instead of `NO_RECOMMENDATION` (review L-1). An analysis without a recommendation still
  answers 422 `NO_RECOMMENDATION`.
* Still read-only: nothing stored, not approvable.

## Alternatives considered

1. Optional `comparison` on `ScenarioDetail`: changes a frozen v1 model shared by every
   scenario endpoint, and is a circular import. Rejected.
2. A new endpoint (`my-plan:compare`): two endpoints for one concept. Rejected.

## Done in #51 (for review)

`schemas.MyPlanDetail`, catalog response, handler, `evaluate_my_plan(recommended=...)`
(keyword-only, default keeps the old behaviour), `make contracts` (OpenAPI, TS types,
ENDPOINT_CATALOG), PostgreSQL test (`tests/platform/test_ai_api.py`: comparison against the
stored recommendation, matched plan, infeasible plan, INVALID_PLAN), Decisions page shows
"Against the recommendation: €X more / less" and the decisive differences (vitest).
