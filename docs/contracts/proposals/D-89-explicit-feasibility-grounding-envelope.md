# Proposal D-89: required actions, verified copilot answers, safety envelope as an analysis

Status: **proposed**. Wassim approved the direction (2026-12-12); it still needs approval from
every owner whose tickets consume these contracts (CHANGE_PROCESS step 6). All three
changes are **additive**: they add optional fields and new enum members. No field is renamed or
removed, and old clients keep working.

| Contract | Change | Consumers to approve |
|---|---|---|
| `ActionContribution` (frozen, ActionAttribution) | `required_for_feasibility: bool \| null` | Soultane (AI-10), Aya 1 (Decisions UI) |
| `CopilotReply` (`api/v2/schemas.py`) | `grounded: bool = false`, `answer_source: AnswerSource \| null` | Soultane (AI-14), Aya 1 |
| `AnalysisKind`, `CreateAnalysis` | `safety_envelope` member; `plan: PlanRef \| null` (`{analysis_id, plan_id}`) | Aya 2 (RES-03), Aya 1 |
| `JobKind` | `analysis.safety_envelope` (CPU queue) | Aya 2 |
| Endpoint `GET /orgs/{org}/safety-envelope` | 501 → implemented (latest envelope on the active snapshot) | Aya 2, Aya 1 |
| Migration `0010_safety_envelope_analysis` | `analyses.kind` CHECK gains `safety_envelope` | Wassim |

## 1. Required actions, recommendations, verified feasibility (attribution)

`required_for_feasibility = true` means the engine evaluated the plan **without** this action and
found it infeasible. The action is therefore **required**, and its deltas describe a plan that is
not allowed. `false` means the plan stays feasible without the action, so its deltas are its
value as a **recommendation**. Attribution exists only for a plan the engine has verified as
feasible (422 `PLAN_INFEASIBLE` otherwise), so a 200 response is itself the **verified
feasibility**. The values come from `explain.attribute().infeasible_without`; no extra
evaluations are run.

## 2. Copilot answers marked verified only when verified

`grounded = true` only when `explain.check()` passes. That check requires every sentence to cite
engine results computed for this request, and every figure in a sentence to appear in the
results it cites. A fixed answer to an unsupported question is never `grounded`.
`answer_source` reports who read the question (D-87): `live_model`, `recorded_model`, `rules`,
`rules_after_model_failure` or `model_output_rejected`. A deterministic fallback is never
`live_model`.

## 3. Safety envelope: explicit request, durable job, Aya 2's algorithm

`POST /analyses` with `{"kind": "safety_envelope", "incident_uuid", "snapshot_hash",
"idempotency_key", "plan": {"analysis_id", "plan_id"}}` names the organization (path), the
immutable snapshot (content hash, which must be the active one), the incident, and the candidate
plan.

- **Validation** happens inside the tenant transaction (RLS). The plan must be a scenario of a
  **succeeded `recover` analysis** of the same incident on the same snapshot; otherwise the
  request fails with 422 `UNKNOWN_PLAN`. Another tenant's analysis does not exist for the
  requester.
- **Idempotency:** the plan reference is part of the stored request. The same key with another
  plan answers 409 `IDEMPOTENCY_CONFLICT`.
- **Job:** it uses the existing report seam (`app.jobs.analysis_reports`), which provides leases,
  cancellation, the run-time limit, SSE progress and the fenced commit. The worker re-evaluates
  the plan **exactly** as the recover analysis stored it (`analysis_context.evaluated`: same
  scenario id, state hash, metrics and engine version, else the job fails with that code). It
  then calls Aya 2's `envelope.safety_envelope` unchanged:
  - coarse grid, then bisection to 1 minute;
  - `NON_MONOTONE` when the outcome changes and changes back: the grid, with no number;
  - `UNAVAILABLE` with a reason.
- **Budget:** evaluations are capped by `TRACE_ANALYSIS_MAX_SIMULATIONS` through
  `CheckedEngine`. When the budget runs out, the job fails with `EVALUATION_BUDGET_EXHAUSTED`;
  a partial envelope is never stored.
- **Read:** `GET /safety-envelope` serves the newest succeeded envelope on the active snapshot
  (404 when there is none, or after the snapshot changed). Its `plan_id` names the plan.

Tests (PostgreSQL):
- `tests/platform/test_safety_envelope.py`: the stored report equals the pure function's report,
  every connection appears exactly once, and non-monotone rows carry no number. Also covers
  validation, isolation, idempotency and budget exhaustion.
- `tests/tenancy/test_two_tenants.py`: tenant B gets 404.
- `tests/platform/test_ai_api.py`: `required_for_feasibility` agrees with evaluating each
  leave-one-out plan through my-plan; `grounded` and `answer_source` behave as described.
