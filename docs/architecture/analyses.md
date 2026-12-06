# Recover analyses (ENG-05)

Status: **in review** (stacked PR on PLT-02/03 #7 and ENG-01 #6). Owner: Wassim. Reviewer:
Soultane. Decisions: D-31 to D-36 in [../decisions.md](../decisions.md). Team handoff:
[../team/ENG05_ANALYSES_GUIDE.md](../team/ENG05_ANALYSES_GUIDE.md).

A **recover analysis** answers: "this incident happened on our active snapshot; what are the
evaluated recovery plans and which is the best evaluated feasible alternative?" It runs on the
durable job platform (PLT-03) with the deterministic engine on snapshots (ENG-01), and reuses
the existing recovery functions unchanged.

Everything on this page is implemented and tested. What is not implemented is listed under
[Limits](#limits).

## Endpoints

| Call | Answers |
|---|---|
| `POST /api/v2/orgs/{org}/incidents` (IncidentDraft, optional `Idempotency-Key`) | 201 new · 200 replay · 409 `SNAPSHOT_NOT_ACTIVE` / `NO_ACTIVE_SNAPSHOT` / `IDEMPOTENCY_CONFLICT` · 422 `UNKNOWN_SUBJECT`, `DURATION_REQUIRED`, `INCIDENT_AFTER_ARRIVAL`, `INCIDENT_OUTSIDE_HORIZON`, `INCIDENT_TIME_NOT_SUPPORTED` |
| `GET …/incidents?cursor=&limit=` | `Page[IncidentView]`, newest first |
| `POST …/analyses` (`CreateAnalysis`) | 202 new (AnalysisView with its queued job) · 200 replay · 409 `IDEMPOTENCY_CONFLICT`, `SNAPSHOT_NOT_ACTIVE`, `INCIDENT_SNAPSHOT_MISMATCH` · 422 `UNKNOWN_INCIDENT` · 422 `VALIDATION_ERROR` (`incident_uuid` missing for `recover`/`robustness`, given for `n1_scan`) · 429 · 501 for `n1_scan` (RES-02) and `robustness` (RES-04) until their computation is registered ([below](#report-analyses-n1_scan-robustness)) |
| `GET …/analyses/{id}` | `AnalysisView`: `scenarios` empty until the job succeeds, then all at once |
| `GET …/analyses/{id}/scenarios/{scenario_id}` | v1-shaped `ScenarioDetail` (plan, result, events, causal paths, overlay) |
| `GET …/jobs/{job_id}/events` (SSE) | progress of the analysis job (PLT-03) |

Permissions: `incident:report`, `analysis:run`, `analysis:read`. Another organization's
incident, analysis or scenario is always 404. In production the identity seam answers 501
until TEN-02 (fail closed, D-27).

## 1. Components

```mermaid
flowchart LR
  UI[Client / UI] -->|HTTP + cookie| API[/api/v2 analyses_api.py/]
  API --> IS[IncidentStore]
  API --> AS[AnalysisStore]
  AS -->|same transaction| JS[JobStore.enqueue_in]
  IS & AS & JS --> PG[(PostgreSQL<br/>RLS FORCE)]
  W[worker process<br/>app.jobs.worker] -->|claim / heartbeat / fenced writes| PG
  W --> H[analysis_recover.recover]
  H --> P[SnapshotEnginePort]
  P --> SE[SnapshotEngine ENG-01]
  H --> R[app.recovery<br/>greedy_plan · search_plans · rank]
  R -->|EnginePort| P
  UI -->|SSE| API
```

The handler imports `app.recovery` and `app.engine`, never `app.agents` (architecture rule
in `tests/architecture`): no LLM runs in ENG-05.

## 2. Creating an analysis (one transaction)

```mermaid
sequenceDiagram
  participant C as Client
  participant A as API
  participant DB as PostgreSQL (tenant_tx)
  C->>A: POST /analyses {kind: recover, incident_uuid, snapshot_hash, idempotency_key}
  A->>A: kind recover? (else 501) · hash / key format (else 422)
  A->>DB: BEGIN · set app.tenant_id
  A->>DB: advisory lock (tenant, key)
  alt key already used by an analysis
    DB-->>A: same request → 200 existing · different → 409
  else new
    A->>DB: active snapshot hash = request? (else 409 SNAPSHOT_NOT_ACTIVE)
    A->>DB: incident exists (else 422) and on that snapshot (else 409)
    A->>DB: INSERT jobs (analysis.recover, key) + QUEUED event (quota → 429)
    A->>DB: INSERT analyses (job_id)
    A->>DB: COMMIT
    A-->>C: 202 AnalysisView {job: queued, scenarios: []}
  end
```

If any step fails, neither the job nor the analysis exists (tested by forcing the analysis
insert to fail after the job insert).

## 3. Worker execution

```mermaid
sequenceDiagram
  participant W as worker
  participant DB as PostgreSQL
  participant H as recover()
  participant E as SnapshotEnginePort
  W->>DB: trace_claim_job (lease, fencing token, attempt+1) → STARTED
  W->>H: ctx, RecoverJob{analysis_id, incident_uuid, snapshot_hash, max_simulations}
  H->>DB: incident of the analysis (tenant_tx)
  H->>DB: load_by_hash (hash re-checked)
  H->>H: SnapshotEngine.prepare · engine_incident(draft)
  loop every engine evaluation
    H->>E: impact / evaluate
    E->>H: checkpoint (cancel · timeout · lease)
    H-->>DB: PROGRESS every 10 evaluations (≥ 0.25 s apart)
  end
  H-->>W: Finalize(result, write)
  W->>DB: BEGIN · fence check (status running AND token) · write scenarios · SUCCEEDED + outbox · COMMIT
```

## 4. The recovery pipeline (no second implementation)

```mermaid
flowchart TD
  I[IncidentDraft<br/>any IncidentKind] --> X[engine_incident<br/>decision_time = at_min]
  X --> N[impact: no action]
  N --> G[greedy_plan<br/>first feasible nearest replacement]
  G --> S[search_plans<br/>bounded beam search, budget = max_simulations]
  S --> K[keep: no action, greedy, best 3 search plans]
  K --> RK[rank: objective € · critical breaches · action count · total hold · plan id<br/>feasible only]
  RK --> REC[recommended_plan_id = best evaluated feasible alternative<br/>or null when none is feasible]
  K --> ROWS[ScenarioMetricsV2 in minor units + ScenarioDetail]
```

These are the functions the v1 `/api/runs` flow uses; `SnapshotEnginePort` lets them run on a
`SnapshotWorld` (D-33). The recommendation is never called optimal: `search.exhaustive` is
always false.

## 5. States of an analysis

```mermaid
stateDiagram-v2
  [*] --> queued: POST /analyses (analysis + job)
  queued --> running: claim
  queued --> cancelled: cancel
  running --> succeeded: fenced write of scenarios + result
  running --> queued: retryable error / lease expired (backoff)
  running --> failed: permanent error (RESULT_CONTRACT_LIMIT, HANDLER_ERROR, ...)
  running --> cancelled: checkpoint after cancel request
  succeeded --> [*]
  failed --> [*]
  cancelled --> [*]
```

The analysis has no state of its own: it is the state of its job. Scenarios exist only for
`succeeded`.

## 6. Data model (migration 0003)

```mermaid
erDiagram
  organizations ||--o{ incidents : has
  organizations ||--o{ analyses : has
  snapshots ||--o{ analyses : "pinned by content_hash"
  incidents ||--o{ analyses : analysed
  jobs ||--|| analyses : computes
  analyses ||--o{ analysis_scenarios : evaluates
  incidents {
    uuid tenant_id PK
    uuid id PK
    text kind
    text snapshot_id
    jsonb draft
    text idempotency_key "unique per tenant, nullable"
  }
  analyses {
    uuid tenant_id PK
    uuid id PK
    text kind
    uuid incident_id FK
    text snapshot_hash
    uuid job_id "unique"
    text idempotency_key "unique per tenant"
    jsonb request
    text engine_version "set on success"
    text recommended_plan_id "set on success"
  }
  analysis_scenarios {
    uuid tenant_id PK
    uuid analysis_id PK
    text scenario_id PK
    int position
    bool feasible
    int rank "null when infeasible"
    jsonb metrics "ScenarioMetricsV2"
    jsonb unchecked
    jsonb detail "ScenarioDetail"
  }
```

All three tables: RLS `ENABLE` + `FORCE`, tenant policy, app role grants only. A test checks
that every table with a `tenant_id` column forces RLS.

## 7. A stale worker cannot overwrite a result

```mermaid
sequenceDiagram
  participant W1 as worker 1 (slow)
  participant DB as PostgreSQL
  participant W2 as worker 2
  W1->>DB: claim (token 1)
  Note over W1: computes, lease expires
  DB->>DB: reaper: running → queued (RETRY_SCHEDULED)
  W2->>DB: claim (token 2) · computes
  W2->>DB: fenced write (token 2) → succeeded, scenarios
  W1->>DB: fenced write (token 1)
  DB-->>W1: LeaseLost: transaction rolled back, nothing written
```

Tested both in-process (stale claim) and with real worker processes (SIGKILL during a
1,000-evaluation analysis, recovered by a second worker; scenarios written once).

## 8. Failure handling

```mermaid
flowchart TD
  E[error in the handler or the write] --> C{kind}
  C -->|Cancelled at a checkpoint| X[cancelled · no scenarios]
  C -->|RetryableError, DB OperationalError, timeouts| R[queued again, backoff 2^attempt s + jitter<br/>error_code TRANSIENT · nothing written]
  C -->|PermanentError: RESULT_CONTRACT_LIMIT, INCIDENT_*, SNAPSHOT_*| F[failed with that code]
  C -->|any other exception| H[failed HANDLER_ERROR]
  R -->|attempts left| W[next claim recomputes from the immutable snapshot]
  R -->|no attempts left| F
```

The engine is pure and the input is immutable, so a retry recomputes the same result
(asserted: two analyses of one incident give identical scenarios).

## Result (`job.result`, schema `analysis.recover/1`)

```json
{
  "schema": "analysis.recover/1",
  "origin": "ENGINE",
  "provenance": {"origin": "ENGINE", "snapshot_hash": "sha256:…", "engine_version": "1.0.0"},
  "recommended_plan_id": "P-SEARCH-c5a67b90f0",
  "recommendation_basis": "best evaluated feasible alternative",
  "goal_achieved": true,
  "scenario_count": 5,
  "search": {"strategy": "no_action+greedy+beam_search", "evaluation_budget": 100,
             "evaluations_used": 102, "search_evaluations": 100, "exhaustive": false},
  "not_modelled": ["per-vehicle cost per km (deadhead uses costs.deadhead_per_km)"],
  "unchecked": {},
  "replay": {"schema": "trace.replay/1", "snapshot_hash": "sha256:…", "engine_version": "1.0.0",
             "run": {"max_simulations": 100, "beam_width": 6, "depth": 4, "keep": 3, "seed": null},
             "evaluations": {"count": 102, "digest": "sha256:…"}, "scenarios": [ ... ],
             "llm_outputs": [], ...}
}
```

`replay` (ENG-02) is what `app.platform.replay.replay_analysis` needs to re-run the analysis
without any model call and compare: see
[Deterministic replay](snapshot-v2.md#deterministic-replay).

Money is integer minor units in `metrics` (`Money{amount_minor, currency}`). No percentage
is reported anywhere (so no division by a zero baseline). The euro values inside
`ScenarioDetail` are display values derived from the same integers.

## Report analyses (n1_scan, robustness)

`n1_scan` (RES-02) and `robustness` (RES-04) are **Aya 2's** analyses. The platform runs
them exactly like `recover` (same `POST /analyses`, same transaction: idempotency, active
snapshot, incident checks, quota, RLS; same worker, SSE progress, cancellation, lease fence),
but it contains no resilience algorithm. Module: `backend/app/jobs/analysis_reports.py`.

**The seam.** A report computation is a function

```python
def compute(inputs: ReportInputs) -> VulnerabilityReport | RobustnessReport: ...
```

`ReportInputs`: `tenant_id`, `analysis_id`, `snapshot` (the exact `WorldSnapshotV2`, loaded
by content hash and re-hashed), `snapshot_hash`, `incident` (the engine `Incident` built with
`engine_incident`, same rules as recover; `None` for `n1_scan`), `engine_version`
(`app.engine.simulator.ENGINE_VERSION`), `evaluation_budget` (`TRACE_ANALYSIS_MAX_SIMULATIONS`),
`checkpoint()` (call before each engine evaluation: raises on cancel, timeout, lease loss; do
not catch it) and `progress(fraction, message)` (SSE event + checkpoint; one transaction, so
not in tight loops).

**Registration.** `register_report(kind, compute)` registers the computation **and** the
job kind (`analysis.n1_scan` / `analysis.robustness`, queue `cpu`, `direct=False`). It runs at
import time from a fixed list, `_register_module_reports()` at the bottom of
`analysis_reports.py`, which is imported by the job registry in the API and in the worker.
On this branch the list is empty, so both kinds answer **501 `NOT_IMPLEMENTED`** with
`details: {ticket: RES-02 | RES-04, owner: Aya 2}` (no mock results). Aya 2 adds one line:

```python
def _register_module_reports() -> None:
    from app.resilience import jobs  # noqa: F401  (registers n1_scan, robustness)
```

and in `app/resilience/jobs.py` (her module; it needs only this seam from `app.jobs`, and
that one import line is the only place `app.jobs` refers to `app.resilience`):

```python
from app.jobs.analysis_reports import ReportInputs, register_report

def _n1(inputs: ReportInputs) -> VulnerabilityReport:
    ...  # her choices: failure template, search, budget split; inputs.checkpoint() per evaluation

register_report("n1_scan", _n1)
register_report("robustness", _robust)
```

**What the job checks** before storing: the analysis row matches the job (kind, snapshot,
incident), the returned object is the kind's model (`REPORT_TYPE_MISMATCH`), it re-validates
(`REPORT_INVALID`), and `report.provenance.snapshot_hash` equals the analysis snapshot
(`REPORT_SNAPSHOT_MISMATCH`: a report for another snapshot is never stored). Engine input
errors are `ENGINE_INPUT_ERROR`; unsupported incidents keep their `engine_incident` code. All
are permanent (no retry); messages are fixed texts, never exception text. Any other exception
is `HANDLER_ERROR` (worker rule).

**Result** (`job.result`, schema `analysis.<kind>/1`), committed with the analysis row's
`completed_at` / `result_schema` / `engine_version` in the fenced success transaction:

```json
{
  "schema": "analysis.n1_scan/1",
  "analysis_id": "…",
  "origin": "ENGINE",
  "report": { "provenance": {…}, "failures": […], "coverage": {…} },
  "provenance": {"origin": "ENGINE", "snapshot_hash": "sha256:…", "engine_version": "1.0.0",
                 "incident_uuid": null, "evaluation_budget": 100}
}
```

`origin` is the report's own `provenance.origin`, stored as given (honesty rule: only
`ENGINE` reports may be shown as results). No scenario rows are written; `AnalysisView.scenarios`
stays empty for report kinds.

**Read side** (for Aya 2's GET endpoints; the routes are hers, not added here):

- `AnalysisStore.latest_report(tenant_id, kind, snapshot_hash) -> StoredReport(analysis_id,
  report) | None`: the newest **succeeded** analysis of that kind on that snapshot (by
  completion time); queued, running, failed and cancelled ones never count.
- `AnalysisStore.report(tenant_id, analysis_id, kind) -> dict | None`: that analysis's report,
  or None if it does not exist for this tenant, is another kind, or has not succeeded (use
  `get` for the job status).

Handler sketch for `GET …/vulnerabilities` and `GET …/analyses/{id}/robustness`:

```python
found = AnalysisStore(ctx.engine).latest_report(ctx.tenant_id, "n1_scan", active_hash)
if found is None: raise NotFound("no vulnerability report for the active snapshot")
return VulnerabilityReport.model_validate(found.report)

report = AnalysisStore(ctx.engine).report(ctx.tenant_id, _uuid(analysis_id, "analysis"), "robustness")
if report is None: raise NotFound("robustness report not found")
return RobustnessReport.model_validate(report)
```

**What stays Aya 2's:** the algorithms (`app/resilience/n1.py`, `robust.py`), which failures,
plans and repair grid to evaluate, the budget split, the GET routes and their response
shapes, and the golden oracles. Tests: `tests/platform/test_analysis_reports.py` registers
**test-fixture** computations only (one real no-action engine evaluation per vehicle; not an
N-1 scan) to verify 501, 202 + worker + stored report, snapshot / type mismatch never stored,
replay and conflict, tenant isolation, cancellation and `latest_report` ordering.

## Verification

- Golden (docs/golden/demo_expected.json, hand-computed by Aya 2, **draft**): on
  `demo_mini.v2` with T-07 down at minute 500 for 90 min the analysis gives no action 330000,
  greedy 166000 and best 6500 minor units (€3,300 / €1,660 / €65) with the oracle's counts.
  The test reads the oracle file; nothing was regenerated.
- `tests/platform/test_analyses.py` (PostgreSQL, app role): end to end API → DB → worker →
  SSE, determinism, replay/conflict, preconditions, atomic creation, quota, incident rules
  and pagination, tenant isolation (HTTP and RLS), permissions, production fail-closed,
  persistence failure (retried, written once), unexpected write error (permanent, nothing
  written), stale worker, cancellation between evaluations, SIGKILL recovery, non-EUR
  snapshot (explicit `RESULT_CONTRACT_LIMIT`). Fence, atomicity and cancellation tests were
  mutation-checked.
- Docker: `scripts/smoke_analyses.py` against the compose `platform` profile (real worker
  container) and a local API: compile → activate → incident → analysis → SSE → detail.

## Performance (measured, `scripts/bench_analyses.py`, 10 runs, one worker)

Darwin x86_64, Python 3.12, PostgreSQL 16 in Docker on the same machine, 2026-12-05.

| Snapshot | Budget | Engine evaluations | Create (p50 / p95) | Worker execution (p50 / p95) |
|---|---|---|---|---|
| demo_mini (5 vehicles, 4 legs) | 100 | 102 | 17 / 25 ms | 213 / 324 ms |
| demo_mini | 300 | 167 (search space smaller than the budget) | 15 / 26 ms | 312 / 351 ms |
| generated_s7_v50 (50 vehicles, 50 legs) | 100 | 102 | 17 / 25 ms | 1.16 / 1.40 s |
| generated_s7_v50 | 300 | 302 | 17 / 24 ms | 3.24 / 3.72 s |

Execution is dominated by engine evaluations (about 11 ms each at 50 vehicles here).
These are measurements on one laptop, not guarantees.

## Limits

- **Incident kinds:** all four `IncidentKind`s (ENG-04, D-49/D-50). `LEG_DELAY` and
  `SITE_DISRUPTION` need `expected_duration_min`; an unknown one is a robustness grid (RES-04).
- **Multi-day and non-EUR:** analyses need the v1 result detail (EUR, timeline ≤ minute
  2880). Otherwise `RESULT_CONTRACT_LIMIT`; incidents after minute 2880 are refused (D-34).
- **No provenance field on AnalysisView:** provenance is in `job.result` (D-32, contract
  proposal).
- **No Pareto set, no SearchCoverage, no AI candidates:** AI-* tickets (Soultane).
- **No approval / decision record:** ENG-06.
- **Activation:** `SnapshotStore.activate` exists; the HTTP endpoint is TEN-06 (Aya 1).
