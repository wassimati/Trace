# Cross-team handoffs (canonical)

One row per dependency between tickets. Maintained by the producer. **Available** means the code
exists on the named branch and its CI is green. It does **not** mean reviewed or merged: until
the PR is merged into `develop`, consume it provisionally (commands below) and keep your own
ticket's status honest ("built on unmerged #N").

Status words: **merged** (in `develop`) · **in review** (PR open, CI green, no approval yet) ·
**in progress** · **not started**.

Last updated: 2026-12-06.

**Shared baseline:** everything below is combined, with the conflicts resolved, in
`origin/integration/v2-shared`. Its guide, `docs/implementation/SHARED_BASELINE.md` on that branch,
is the authoritative source for: what is in it, the safe sync commands per member, the RES-02/05/06/07
handoffs (with a real metrics sample) and the TEN-08 review. The rows below are kept for history.

## Aya 2 (RES-*)

| Consumer | Needs | Producer status | Git reference | Can start now? |
|---|---|---|---|---|
| RES-02 driver part | a driver incident type | **ENG-04 engine in review**: PR #19 (stacked on #6), all three new kinds; v2 API/worker wiring PR #21 (stacked on #11) | engine: `origin/feat/v2-wassim-eng04-driver` @ `135ed03`; API: `origin/feat/v2-wassim-eng04-api` @ `833fc6d` | **Yes**, provisionally |
| RES-03 safety envelope | ENG-01 (engine on WorldSnapshotV2) | **in review**: PR #6 | `origin/feat/v2-wassim-engine-platform` @ `5afc2ba` | **Yes**, provisionally |
| RES-04 robust grid | ENG-05 (analysis on the worker; `SnapshotEnginePort`) | **in review**: PR #8 (contains #6, #7) | `origin/feat/v2-wassim-eng05-analyses` @ `1e978a2` | **Yes**, provisionally |
| RES-05 graph views | RES-02 and RES-04; analyses API for report kinds | report-analyses seam **in review**: PR #34 (n1_scan/robustness run your registered computation as tenant jobs; 501 until registered) | `origin/feat/v2-wassim-analysis-reports` | **Yes**, provisionally |
| RES-06 two-tenant tests | PLT-03 (job API) **and** TEN-03 (Aya 1) | PLT-03 **in review** (PR #7); TEN-03 **built** on `feat/v2-aya1-tenant-operations` (no PR yet) | `origin/feat/v2-wassim-platform-jobs` @ `7902aa4` | **Partly**: job, SSE and analysis routes now; membership/import routes wait for TEN-03 |
| RES-07 Grafana dashboards | PLT-06 metrics | **in review**: PR #23 (stacked on #20 → #11) | `origin/feat/v2-wassim-plt06-observability`; names in `docs/observability/METRICS.md` | **Yes**, provisionally |

### How to consume a provisional dependency without touching your branch

```bash
git fetch origin
git switch -c try/res02-driver origin/feat/v2-aya2-resilience-verification   # a throwaway branch
git merge --no-ff origin/feat/v2-wassim-eng04-driver                        # or the ref from the table
make tasks      # only if docs/team/*/TASKS.md conflicts: the views are generated
cd backend && uv run pytest -q
```

Checked on 2026-12-05: `feat/v2-aya2-resilience-verification` + `feat/v2-wassim-eng04-driver`
merges cleanly and the backend suite passes (338 passed, 14 skipped). With #8 or #11, the only
conflict is the generated `docs/team/wassim/TASKS.md` (`make tasks` fixes it). Do **not** open a
PR from the throwaway branch; when #19/#6/#8 merge, rebase or merge `develop` instead.

### RES-02: driver incidents (ENG-04)

```python
from app.domain.incident import DriverUnavailableIncident
from app.engine.simulator import DeterministicEngine
from app.recovery.search import search_plans

inc = DriverUnavailableIncident(target_driver_id="D-03", at=500, unavailable_min=90,
                                decision_time=500)       # unavailable_min=None: rest of horizon
engine = DeterministicEngine()
no_action = engine.impact(world, inc)                    # same World as your vehicle scan
found, used = search_plans(engine, world, inc, budget)   # bounded; greedy_plan works too
```

- Semantics: `docs/engine-spec.md`, "Driver unavailability". The driver's legs (and the deadheads
  they would drive) that have not departed at `at` wait for the return, or are cancelled if the
  duration is unknown. Binding constraint `INCIDENT_DRIVER`. The vehicle stays usable.
- `v2`: all four `IncidentKind`s go through `POST /incidents`, the `analysis.recover` worker and
  the ENG-06 approval reach in PR #21 (new 422 codes `DURATION_REQUIRED`,
  `INCIDENT_AFTER_ARRIVAL`; a driver or site appears as an `INCIDENT` node in scenario graphs).
- **Useful for your oracle:** in the demo world every vehicle has exactly one driver, so the
  **no-action** cost of a driver failure at first use equals that of the vehicle failure. For
  example D-03 at 500 for 90 min gives €3,300, like T-07. **Recovery differs:** the vehicle is
  still usable. Hand-checked: three transfers to L-14 + hold L-30 10 = **€75**; swap L-12 → D-04,
  L-14 → D-03 = **€80** (`backend/tests/engine/test_driver_incident.py`, arithmetic in the
  docstrings).
- Not modelled, so treat as unchecked: driver qualifications or licences, driving and rest-time
  rules, mid-leg absence.

### RES-03: ENG-01

`SnapshotEngine().prepare(snapshot)` → `impact(prepared, incident)` / `evaluate(prepared,
incident, plan)` → `SnapshotEvaluation` (integer minor units, any horizon up to 14 days;
`.detail` is the v1 `SimulationResult` when the timeline ends by minute 2880). Per-leg timings
carry `slack_consumed_min` and `binding_constraint`. `LegDelayIncident(target_leg_id, at, delay_min)` (PR #19, commit `135ed03`) is the natural
primitive for "absorbable delay per connection": the leg arrives `delay_min` later and everything
downstream follows. Hand cases: L-12 +30 at 520 = €3,000 (hold L-30 30 → €0); L-30 +40 at 700 =
€700. `SiteDisruptionIncident(target_site_id, at, closed_min)`: HUB-S closed 600–720 = €3,300.
Both need a duration (unknown durations are a grid, RES-04).

### RES-04: ENG-05

`app.engine.snapshot_port.SnapshotEnginePort(SnapshotEngine(), prepared)` is an `EnginePort` on
one snapshot. Pass it to `search_plans` / `greedy_plan` with `prepared.world` as the world.
`engine_incident(draft, uuid, snapshot)` maps a stored `IncidentDraft`. A robust grid is a loop
over `repair_min` values with one bounded search each. Results stay `ENGINE`. Provenance
(snapshot hash, engine version) is in `job.result` of `analysis.recover` (D-32).

### RES-06: PLT-03

The job API (`POST /api/v2/orgs/{org_id}/jobs`, `GET …/jobs/{job_id}`, `POST …/jobs/{job_id}/cancel`,
SSE `GET …/jobs/{job_id}/events` with `Last-Event-ID`) and the incidents and analyses routes exist with two-tenant tests in
`backend/tests/platform/`. Use the fixtures in `tests/platform/conftest.py` (`make_client`,
`member`, two tenants; dev identity in tests only). Membership, invitation and import routes
are TEN-03 (Aya 1).

### Platform (other consumers)

| Item | Status |
|---|---|
| PLT-04 outbox relay (at-least-once, consumers dedupe by event id) | **in review**: PR #20 (stacked on #11). Register a consumer with `register_consumer(...)` in `app/jobs/outbox.py`; guide in `docs/team/JOB_PLATFORM_GUIDE.md` |

### RES-07: PLT-06

Prometheus targets: the API `/metrics` and each worker on `TRACE_WORKER_METRICS_PORT`
(`ops/observability/prometheus.yml` scrapes both in the compose `observability` profile). Main
series: `trace_jobs{queue,status}`, `trace_jobs_by_kind{queue,kind,status}`,
`trace_job_oldest_ready_seconds{queue}`, `trace_job_expired_leases{queue}`,
`trace_worker_jobs_finished_total{queue,kind,outcome}`, `trace_worker_job_duration_seconds`,
`trace_worker_queue_wait_seconds`, `trace_analysis_recover_seconds{result}`,
`trace_outbox_events{state}`, `trace_http_request_duration_seconds`. Every label is a closed set;
no tenant label exists, by design (D-58). With several API replicas use `max`, not `sum`, on
the PostgreSQL-derived gauges.

## Soultane (AI-*)

| Item | Status |
|---|---|
| Recovery candidate generation for driver, leg-delay and site incidents | added in `app/recovery/` (PR #19, commits `c17687e`, `135ed03`): **your review asked** |
| `google-genai` 3.7.0 retries up to 5 attempts per call unless `HttpRetryOptions(attempts=1)` is passed | finding, your module (`app/agents/gemini_adapter.py`) |
| Gemini terms: only paid services for users in the EEA, Switzerland or the UK | team decision; live AI stays off on the public demo |

## Aya 1 (TEN-*)

| Item | Status |
|---|---|
| TEN-02 identity | managed OIDC options that fit the BFF design: Zitadel Cloud, Auth0 (`docs/infrastructure/` in PR #18) |
| TEN-03 membership, TEN-06 operational state | needed by RES-06 and INT-01. The PostgreSQL repositories (PLT-02, #7), snapshot compile and the operational lock (ENG-06, #11) are available to build on |
