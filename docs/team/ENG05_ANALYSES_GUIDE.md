# Analyses integration guide (ENG-05)

For: Soultane (AI-* on top of analyses, review), Aya 1 (UI: incident form, analysis view,
TEN-02/TEN-06), Aya 2 (RES-04 robustness, streams, golden checks, dashboards), and whoever
takes ENG-06 (approval). Architecture: [analyses.md](../architecture/analyses.md). Platform
basics: [JOB_PLATFORM_GUIDE.md](JOB_PLATFORM_GUIDE.md). Questions: Wassim.

Status: **in review**, stacked on PR #7 (PLT-02/03) and PR #6 (ENG-01). Build on it after
those merge into `develop`; until then branch from `feat/v2-wassim-eng05-analyses`.

## Run it

```bash
make platform-test                       # all tests/platform, including test_analyses.py
# or the full stack + a real request flow (see the script's docstring):
uv run --directory backend --group platform python ../scripts/smoke_analyses.py
```

## The flow (everyone)

```text
POST /orgs/{org}/incidents      {kind: VEHICLE_BREAKDOWN, subject_id, snapshot_id (active),
                                 at_min, expected_duration_min|null, reported_at, proposed_by}
  -> 201 {incident_uuid, draft, created_at}
POST /orgs/{org}/analyses       {kind: "recover", incident_uuid, snapshot_hash (active),
                                 idempotency_key}
  -> 202 {analysis_id, job: {job_id, status: queued}, scenarios: []}
GET  /orgs/{org}/jobs/{job_id}/events   (SSE)  QUEUED, STARTED, PROGRESS…, SUCCEEDED
GET  /orgs/{org}/analyses/{analysis_id}
  -> scenarios [{scenario_id, plan_id, metrics: ScenarioMetricsV2, feasible}],
     recommended_plan_id, job.result (provenance, search usage, unchecked, not_modelled)
GET  /orgs/{org}/analyses/{analysis_id}/scenarios/{scenario_id}  -> ScenarioDetail (v1 shape)
```

Rules worth knowing:

- Both creates are idempotent: reuse the key when retrying the same intent; a new intent
  gets a new key. The analysis key is also its job key, so do not reuse a key from
  `POST /jobs`.
- `snapshot_hash` must be the active snapshot. After a new activation, old incidents give
  `409 INCIDENT_SNAPSHOT_MISMATCH`: report the incident again on the new snapshot.
- `metrics.*.amount_minor` is the authoritative money (integer, `currency`); the euro
  numbers inside `ScenarioDetail` are display values.
- "Recommended" means **best evaluated feasible alternative** among the scenarios shown,
  never "optimal". `recommended_plan_id = null` means no evaluated plan was feasible.
- Terminal failures to show to users: `RESULT_CONTRACT_LIMIT` (multi-day or non-EUR
  snapshot, D-34), `INCIDENT_*`, `SNAPSHOT_*`, `HANDLER_ERROR`.

## Soultane (reviewer; AI-05/AI-10/AI-11 and the Pareto/coverage work)

- The worker composes your recovery functions (`greedy_plan`, `search_plans`, `rank`) through
  `SnapshotEnginePort` (`backend/app/engine/snapshot_port.py`), an EnginePort over a prepared
  snapshot. `ports.py` is untouched. Please review that the port is faithful to the frozen
  contract (`options_for_leg`, `alternatives` delegate to the engine on the SnapshotWorld).
- `run_recovery` is **not** called: `app.jobs` may not import `app.agents`. AI candidates
  therefore need a deliberate design: either an `ai.*` job on the `io` queue that writes
  typed `RecoveryPlan` proposals, evaluated by the engine in `analysis.recover`, or an
  architecture change recorded as an ADR. Your call; I will review.
- Your endpoints can read the stored rows: `analysis_scenarios` (plan in `detail.plan`,
  `metrics`, `rank`) per analysis. `my-plan` (AI-11) can evaluate an operator plan with
  `SnapshotEngine.evaluate` on the analysis snapshot (`load_by_hash`) and the analysis
  incident (`engine_incident`).
- `pareto` / `coverage` on `AnalysisView` are yours (FEATURE_SPECS 2.1 / 2.7).
  `search_plans` does not report expanded or pruned nodes; coverage needs that instrumented
  there, not guessed in the handler.

## Aya 1 (UI, TEN-02, TEN-06)

- Incident form: only `VEHICLE_BREAKDOWN` today; disable the other kinds with "ENG-04".
  `expected_duration_min = null` means unknown repair time.
- Analysis page: stream the job (same SSE code as jobs), then load the analysis; show
  `job.result.provenance` (snapshot hash, engine version) and `search.evaluations_used /
  evaluation_budget` next to the recommendation.
- D-27 (identity seam), D-29 (first snapshot via `POST /jobs`), D-30 (network table) still
  need your review. TEN-06 (activation endpoint) is needed before a user can run analyses
  without a script.

## Aya 2 (RES-04, golden, observability)

- `kind: robustness` answers 501 with `ticket RES-04`. Suggested shape: a new handler kind
  `analysis.robustness` registered with `direct=False` and its own store method, reusing
  `AnalysisStore.create`'s transaction pattern and `Finalize` for atomic results.
- Golden: `test_recover_end_to_end_api_db_worker_sse_and_golden` reads
  `docs/golden/demo_expected.json` (your oracle, still draft). If the oracle changes after
  sign-off, the test follows the file; nobody edits expected values to match the engine.
- Job metrics already cover analyses (`trace_jobs{queue="cpu",…}`); no new metric was added.

## ENG-06 (approval) handoff

ENG-06 can rely on: `analyses (id, snapshot_hash, incident_id, engine_version,
recommended_plan_id)`, `analysis_scenarios (scenario_id, plan_id, metrics, detail.plan)`,
both immutable after success. A decision should pin `(analysis_id, scenario_id,
snapshot_hash, engine_version)` and re-check that the snapshot is still active. Nothing for
approval exists yet.
