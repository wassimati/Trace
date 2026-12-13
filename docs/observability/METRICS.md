# TRACE metrics and traces (PLT-06)

Owner: Wassim. Status: **implemented on `feat/v2-wassim-plt06-observability`, in review**.
Consumer: RES-07 (Aya 2, Grafana dashboards and alerts in `ops/observability/grafana/`).
Decision record: [ADR 0011 §Observability](../adr/0011-release-and-deployment.md).

Everything here is **opt-in**. With default settings no metrics endpoint, no worker listener
and no tracing exist.

## 1. One target per process

TRACE runs as one API process plus separate worker processes
(`python -m app.jobs.worker --queue cpu|io`), possibly on different hosts. Counters live in
the process that does the work, so **each process is its own Prometheus target**:

| Target | Endpoint | Enabled by | What it reports |
|---|---|---|---|
| API | `GET /metrics` on the API port | `TRACE_METRICS_ENABLED=true` | Its own HTTP requests, decision approvals, demo runs, open SSE streams, DB pool; **plus queue state read from PostgreSQL at scrape time** (valid for all workers) |
| Each worker | `GET http://<TRACE_WORKER_METRICS_HOST>:<TRACE_WORKER_METRICS_PORT>/metrics` (stdlib HTTP thread) | `TRACE_WORKER_METRICS_PORT` set (or `--metrics-port`); unset = no listener, no extra queries | Its own claims, outcomes, execution time, queue wait, heartbeats, recovered leases, DB errors, busy flag, last poll; analysis.recover timing |

The API's `/metrics` does **not** contain worker counters. Aggregate across workers with
`sum by (...)` over the `trace-worker` job. Queue gauges come from the database, so every API
replica reports the same value: aggregate them with `max`, never `sum`.

A worker that restarts starts its counters again from zero (Prometheus `rate`/`increase`
handle resets). A worker serving metrics creates every series it can produce at zero at
start (its queue's kinds only), so the first event is visible to `increase()`.
Short-lived `--once` workers are not meant to be scraped.

## 2. Configuration and authentication

| Variable | Default | Meaning |
|---|---|---|
| `TRACE_METRICS_ENABLED` | `false` | API `/metrics` (404 when off) |
| `TRACE_METRICS_TOKEN` | unset | When set, API and workers require `Authorization: Bearer <token>` (constant-time compare; 401 otherwise). Never logged. Set it whenever a metrics port is reachable outside a private network |
| `TRACE_WORKER_METRICS_PORT` | unset | Worker metrics listener port (`--metrics-port` overrides) |
| `TRACE_WORKER_METRICS_HOST` | `127.0.0.1` | Bind address; `0.0.0.0` only inside a private network (compose does this) |
| `TRACE_OTEL_ENABLED` | `false` | OpenTelemetry traces (section 6) |

Prometheus with a token: add to the scrape job
`authorization: {type: Bearer, credentials_file: /etc/prometheus/trace-metrics-token}` and
mount that file read-only. Never write the token into `prometheus.yml`.

## 3. Metric inventory

Units are in the name (`_seconds`, `_total`). Labels are closed sets: `queue` ∈ {cpu, io};
`kind` ∈ the `JobKind` enum (anything else is reported as `other`); `status` ∈ the job or run
status enum; `outcome`/`result` ∈ the fixed sets below. No metric carries a tenant, user,
job, decision, session or run identifier, a raw path, or exception text (tested). Each family
also has a series cap; overflow is counted in `trace_metrics_series_dropped_total{metric}`.

### API process (`/metrics`)

| Metric | Type | Labels | Meaning |
|---|---|---|---|
| `trace_http_requests_total` | counter | method, route (template), status | Requests |
| `trace_http_request_duration_seconds` | histogram | method, route | Latency (buckets 5 ms – 5 s) |
| `trace_decision_approvals_total` | counter | outcome (approved, replayed, stale, conflict, forbidden, unverified_constraints, infeasible, invalid, not_found, error) | Decision approvals (ENG-06) |
| `trace_demo_run_duration_seconds` | histogram | mode (DETERMINISTIC, HYBRID), status (RunStatus) | Demo (v1) runs executed in this process |
| `trace_demo_runs_active` | gauge | – | Unfinished demo runs (SQLite store; only once the demo service exists in this process) |
| `trace_llm_calls_reserved_today` | gauge | – | LLM calls reserved today (UTC) against the daily cap, demo store (`app/persistence/quota.py`) |
| `trace_llm_daily_call_limit` | gauge | – | `TRACE_DAILY_LLM_CALL_LIMIT` (0 = no LLM calls) |
| `trace_llm_budget_limit` | gauge | – | Model requests allowed per UTC day, all processes (D-90) |
| `trace_llm_budget_used_today` | gauge | – | Requests reserved today (UTC) by **all** processes: read from PostgreSQL `trace_llm_used()` at scrape time (absent if the database is unreachable) |
| `trace_llm_requests_total` | counter | purpose (intake, copilot, strategist, benchmark, check), outcome (reply, invalid_reply, budget_refused, timeout, provider_error, invalid_output) | Model requests of this process; `budget_refused` never reached the provider. Also on worker targets |
| `trace_llm_request_seconds` | histogram | purpose | Provider round trip (not recorded for budget refusals; buckets 0.25–30 s). Also on worker targets |
| `trace_ai_answers_total` | counter | purpose, source (live_model, recorded_model, rules, rules_after_model_failure, model_output_rejected) | Who produced each AI-assisted answer; a fallback is never counted as live. Also on worker targets |
| `trace_ai_candidates_total` | counter | verdict (feasible, infeasible) | AI-proposed plans and the deterministic engine's verdict (analysis.recover_ai, worker) |
| `trace_ai_search_effect_total` | counter | effect (ai_better, ai_tie, ai_worse, no_feasible_ai_plan, no_ai_plan) | Best AI plan vs best deterministic plan per AI-assisted analysis (worker) |
| `trace_sse_streams` | gauge | – | Open job event streams in this process |
| `trace_jobs` | gauge | queue, status | Jobs in PostgreSQL, all tenants |
| `trace_job_oldest_queued_seconds` | gauge | queue | Age since creation of the oldest queued job (includes retry backoff) |
| `trace_job_detail_metrics_available` | gauge | – | 1 if the database offers `trace_job_metrics()` (section 4) |
| `trace_jobs_by_kind` | gauge | queue, kind, status | Only when detail metrics are available |
| `trace_job_oldest_ready_seconds` | gauge | queue | Time the oldest *claimable* queued job has waited since it became claimable. Only with detail metrics |
| `trace_job_expired_leases` | gauge | queue | Running jobs whose lease expired and that no reaper has recovered yet. Only with detail metrics |
| `trace_db_pool_connections` | gauge | state (size, checked_out, idle) | This process's SQLAlchemy pool |
| `trace_job_metrics_up` | gauge | – | 1 if queue state was read; 0 if the database was unreachable (the scrape still succeeds) |

### Worker processes (one target each)

| Metric | Type | Labels | Meaning |
|---|---|---|---|
| `trace_worker_start_time_seconds` | gauge | queue | Unix start time of the process |
| `trace_worker_last_poll_timestamp_seconds` | gauge | queue | Unix time of the last completed poll (stale = stuck or DB down) |
| `trace_worker_busy` | gauge | queue | 1 while running a job |
| `trace_worker_claims_total` | counter | queue, kind | Jobs claimed |
| `trace_worker_jobs_finished_total` | counter | queue, kind, outcome (succeeded, failed, cancelled, retried, lease_lost) | Attempts finished. `retried` = back to queued with backoff |
| `trace_worker_job_duration_seconds` | histogram | queue, kind | Claim to final write of one attempt (buckets 50 ms – 600 s) |
| `trace_worker_queue_wait_seconds` | histogram | queue, kind | Claim time − max(created_at, run_after): time a job was claimable before it was claimed (one extra small query per claim, only when metrics are on) |
| `trace_worker_heartbeats_total` | counter | queue, result (ok, lease_lost, error) | Lease renewals |
| `trace_worker_expired_leases_recovered_total` | counter | queue | Expired leases this worker's reaper re-queued, cancelled or failed |
| `trace_worker_db_errors_total` | counter | queue | Polls that failed because the database was unavailable |
| `trace_analysis_recover_seconds` | histogram | result (feasible_found, no_feasible, cancelled, error) | analysis.recover handler time: engine evaluations, search, ranking (excludes the final DB write) |
| `trace_analysis_engine_evaluations_total` | counter | – | Deterministic engine evaluations spent by analysis.recover |
| `trace_db_pool_connections` | gauge | state | This worker's pool |

### Not covered

- **Tokens per call**: not exported (the provider counts are in the V1 run trace only).
  Requests, outcomes, latency and sources are covered above (D-90/D-91); no label carries a
  prompt, a reply, a tenant id or a key.
- Grafana dashboards and alert rules: RES-07 (Aya 2).

## 4. Queue state, RLS and migration 0006

Job tables have `FORCE ROW LEVEL SECURITY` and the app role `trace_app` is `NOBYPASSRLS`, so
the app role cannot count jobs across tenants with a plain query. Queue state therefore goes
through `SECURITY DEFINER` aggregate functions owned by the migration role that return counts
only:

- `trace_job_stats()` (migration 0002, existing): per (queue, status) count and oldest
  queued age. This is what runs today.
- `trace_job_metrics()` (migration `0006_job_metrics`): per (queue, kind, status) count, oldest
  queued age, oldest claimable age and expired-but-unrecovered leases.
  `JobStore.queue_metrics()` checks `to_regprocedure` + `has_function_privilege` on every
  scrape and uses it when present; `trace_jobs{queue,status}` keeps the same series either
  way. On a database before 0006, `trace_job_detail_metrics_available` is 0 and the three
  detail gauges are absent (tested by dropping the function).

Migration `backend/migrations/versions/0006_job_metrics.py` (revises `0005_outbox_relay`, PLT-04):

```sql
CREATE FUNCTION trace_job_metrics()
RETURNS TABLE (queue text, kind text, status text, jobs bigint,
               oldest_queued_s double precision, oldest_ready_s double precision,
               expired_leases bigint)
LANGUAGE sql SECURITY DEFINER STABLE SET search_path = public, pg_temp AS $$
    SELECT j.queue, j.kind, j.status, count(*),
           max(CASE WHEN j.status = 'queued'
                    THEN extract(epoch FROM now() - j.created_at) END),
           max(CASE WHEN j.status = 'queued' AND j.run_after <= now()
                    THEN extract(epoch FROM now() - GREATEST(j.created_at, j.run_after)) END),
           count(*) FILTER (WHERE j.status = 'running' AND j.lease_expires_at < now())
      FROM jobs j GROUP BY j.queue, j.kind, j.status
$$;
REVOKE ALL ON FUNCTION trace_job_metrics() FROM PUBLIC;
GRANT EXECUTE ON FUNCTION trace_job_metrics() TO trace_app;
-- downgrade: DROP FUNCTION IF EXISTS trace_job_metrics();
```

The API scrape also carries the outbox gauges of PLT-04 (`trace_outbox_events{state}`,
`trace_outbox_oldest_seconds{state}`, state ∈ pending/published/failed), read through the
SECURITY DEFINER `trace_outbox_stats()` of migration 0005.

Cost: like `trace_job_stats()`, it scans `jobs` (terminal jobs included) once per scrape
(every 15 s by default). Fine for the current volumes; with a large job history, add a
retention job or restrict terminal statuses to a time window.

## 5. PromQL examples

```promql
# Targets up (API + every worker replica)
up{job=~"trace-api|trace-worker"}

# Queue depth (database truth; max over API replicas)
max by (queue, status) (trace_jobs)
max by (queue) (trace_job_oldest_queued_seconds)

# Job attempts finished per outcome, all workers
sum by (queue, outcome) (increase(trace_worker_jobs_finished_total[5m]))

# Failure ratio of job attempts
sum(rate(trace_worker_jobs_finished_total{outcome="failed"}[5m]))
  / sum(rate(trace_worker_jobs_finished_total[5m]))

# p95 job execution time by kind, and p95 queue wait
histogram_quantile(0.95, sum by (le, kind) (rate(trace_worker_job_duration_seconds_bucket[5m])))
histogram_quantile(0.95, sum by (le) (rate(trace_worker_queue_wait_seconds_bucket[5m])))

# p95 recover analysis time
histogram_quantile(0.95, sum by (le) (rate(trace_analysis_recover_seconds_bucket[15m])))

# A worker that stopped polling for more than a minute
time() - trace_worker_last_poll_timestamp_seconds > 60

# API p95 latency by route (existing dashboard)
histogram_quantile(0.95, sum by (le, route) (rate(trace_http_request_duration_seconds_bucket[5m])))
```

`increase()` extrapolates to the window edges, so small integer counts show as non-integers
(e.g. 1.22 for one event); `histogram_quantile` interpolates inside buckets (estimates, not
measured maxima).

### Alerts (RES-07)

`ops/observability/alerts.yml`, loaded through `rule_files` in `prometheus.yml` and mounted by
`compose.yaml` (profile `observability`). Ten rules in three groups: availability (API down,
queue state unreadable, worker stalled > 2 min, > 5 % 5xx), jobs (oldest queued > 5 min,
expired leases, worker database errors, > 3 failed jobs in 30 min) and AI (daily model budget
used up: info; > 3 provider timeouts/errors in an hour). Thresholds are starting values, not
measured SLOs. No Alertmanager is configured: firing alerts show on Prometheus `/alerts` and in
Grafana; routing (e-mail, chat) is a deployment decision. Checks:

```bash
docker run --rm --entrypoint promtool -v "$PWD/ops/observability:/o:ro" \
  prom/prometheus:v3.5.0 check rules /o/alerts.yml
cd backend && uv run pytest tests/resilience/test_alerts.py   # names documented, file mounted
```

## 6. OpenTelemetry traces (optional, OFF by default)

Enabled only with `TRACE_OTEL_ENABLED=true` **and** the optional dependency group
(`cd backend && uv sync --group otel`; platform image: `--build-arg TRACE_OTEL=true`). If the
flag is on without the group, a warning is logged and tracing stays off. Export is OTLP/HTTP
configured with the standard `OTEL_*` variables (default endpoint `http://localhost:4318`).

- API: one SERVER span per request, named `METHOD /route/{template}`, attributes
  `http.request.method`, `http.route`, `http.response.status_code`, `trace.correlation_id`;
  continues an incoming W3C `traceparent`.
- Worker: one span per job attempt, `job <kind>`, attributes `trace.job.id`, `.kind`,
  `.queue`, `.attempt`, `.outcome`.
- Attributes outside an allowlist are dropped; exceptions are recorded by **type only**
  (`error.type`), never their message; no tenant id, payload, incident text, query string or
  header is exported (tested in `backend/tests/api/test_tracing.py`).
- **Not linked across processes yet**: the API span that enqueues a job and the worker span
  that runs it have different trace ids, because `jobs` has no column for a trace context
  (needs a migration). Correlate them through the logs: the API logs
  `{"event": "job.enqueued", "job_id", "kind", "queue", "correlation_id"}`, the worker logs
  `job.claimed` / `job.finished` with the same `job_id`.
- No collector or tracing backend is part of the compose profiles.

## 7. Local startup

```bash
# PostgreSQL + migrations + cpu/io workers (each worker serves :9101 inside the network)
# + Prometheus (:9090) + Grafana (:3000). Change ports with TRACE_PG_PORT,
# TRACE_PROMETHEUS_PORT, TRACE_GRAFANA_PORT.
docker compose --profile platform --profile observability up -d --build

# The API runs on the host (Prometheus scrapes host.docker.internal:8000):
cd backend && TRACE_METRICS_ENABLED=true TRACE_FEATURE_API_V2=true \
  TRACE_DATABASE_URL=postgresql+psycopg://trace_app:<password>@127.0.0.1:5432/trace \
  uv run --group platform uvicorn app.main:app --port 8000

# A worker on the host instead of compose:
TRACE_DATABASE_URL=... TRACE_WORKER_METRICS_PORT=9102 uv run --group platform \
  python -m app.jobs.worker --queue cpu
curl -s localhost:9102/metrics
```

Prometheus finds every compose worker replica by DNS (`dns_sd_configs` on `worker-cpu` and
`worker-io`), so `docker compose up --scale worker-cpu=3` gives three targets, labelled
`worker_queue`.

## 8. Real sample (2026-12-05)

Produced on the developer's Mac (Docker Desktop), scraped at **2026-12-05T22:13:11Z**, code
from the tree of commit `30fcf7a` (API and worker image). The outputs below are verbatim and
complete (HELP lines and buckets included).

How it was produced:

1. `docker compose -p trace-plt06 --profile platform --profile observability up -d --build`
   (ports moved with `TRACE_PG_PORT=55445 TRACE_PROMETHEUS_PORT=59091
   TRACE_GRAFANA_PORT=53001`): PostgreSQL 16, Alembic migrations, one `worker-cpu` and one
   `worker-io` container with `TRACE_WORKER_METRICS_PORT=9101`, Prometheus, Grafana.
2. One synthetic organization, user and membership inserted with `psql` (as tests do).
3. API on the host: `uvicorn app.main:app --port 8000` with `TRACE_METRICS_ENABLED=true`,
   `TRACE_FEATURE_API_V2=true`, `TRACE_DEV_AUTH=true` (local development identity), the app
   role's database URL. No metrics token (local only).
4. Workload: the synthetic demo snapshot compiled and activated, the T-07 breakdown incident
   reported and one `recover` analysis started over HTTP (`POST .../incidents`,
   `POST .../analyses`), two `smoke.echo` jobs over `POST .../jobs` (one with the injected
   `fail: permanent`), and one demo (v1) run (`POST /api/sessions`, `POST /api/runs`).
   Result: analysis succeeded, one smoke job succeeded, one failed (as injected).
5. API scraped with `curl`, workers with an HTTP GET inside each container, PromQL through
   the Prometheus HTTP API. `grep` found no UUID (tenant, user, job, analysis) in any output.

Reading notes: no job was queued at scrape time, so `trace_job_oldest_queued_seconds` has no
sample; it was taken before migration 0006 existed, so `trace_job_detail_metrics_available`
is 0. The one slow `/metrics` request (2.5–5 s bucket) is the first scrape after start
(imports and pool creation); the next ones took about 25 ms.

Prometheus targets at that time: `trace-api host.docker.internal:8000 up`,
`trace-worker 172.21.0.6:9101 (worker_queue=cpu) up`,
`trace-worker 172.21.0.5:9101 (worker_queue=io) up`.

### PromQL results (Prometheus HTTP API)

```text
## up
success [({'__name__': 'up', 'instance': 'host.docker.internal:8000', 'job': 'trace-api'}, '1'), ({'__name__': 'up', 'instance': '172.21.0.6:9101', 'job': 'trace-worker', 'worker_queue': 'cpu'}, '1'), ({'__name__': 'up', 'instance': '172.21.0.5:9101', 'job': 'trace-worker', 'worker_queue': 'io'}, '1')]
## sum by (queue, outcome) (increase(trace_worker_jobs_finished_total[5m]))
success [({'outcome': 'cancelled', 'queue': 'cpu'}, '0'), ({'outcome': 'failed', 'queue': 'cpu'}, '1.2219463422762873'), ({'outcome': 'lease_lost', 'queue': 'cpu'}, '0'), ({'outcome': 'retried', 'queue': 'cpu'}, '0'), ({'outcome': 'succeeded', 'queue': 'cpu'}, '2.4438926845525746'), ({'outcome': 'cancelled', 'queue': 'io'}, '0'), ({'outcome': 'failed', 'queue': 'io'}, '0'), ({'outcome': 'lease_lost', 'queue': 'io'}, '0'), ({'outcome': 'retried', 'queue': 'io'}, '0'), ({'outcome': 'succeeded', 'queue': 'io'}, '0')]
## sum(increase(trace_worker_jobs_finished_total{outcome="failed"}[5m])) / sum(increase(trace_worker_jobs_finished_total[5m]))
success [({}, '0.3333333333333333')]
## histogram_quantile(0.95, sum by (le, kind) (rate(trace_worker_job_duration_seconds_bucket[5m])))
success [({'kind': 'ai.intake'}, 'NaN'), ({'kind': 'analysis.n1_scan'}, 'NaN'), ({'kind': 'analysis.recover'}, '0.975'), ({'kind': 'analysis.robustness'}, 'NaN'), ({'kind': 'import.validate'}, 'NaN'), ({'kind': 'smoke.echo'}, '0.0475'), ({'kind': 'snapshot.compile'}, 'NaN')]
## histogram_quantile(0.95, sum by (le) (rate(trace_worker_queue_wait_seconds_bucket[5m])))
success [({}, '2.3875')]
## max by (queue, status) (trace_jobs)
success [({'queue': 'cpu', 'status': 'failed'}, '1'), ({'queue': 'cpu', 'status': 'succeeded'}, '2')]
## max by (queue) (trace_job_oldest_queued_seconds)
success []
```

### API `/metrics`

```text
# HELP trace_http_requests_total HTTP requests by route template and status.
# TYPE trace_http_requests_total counter
trace_http_requests_total{method="GET",route="/api/health",status="200"} 1
trace_http_requests_total{method="GET",route="/api/v2/orgs/{org_id}/analyses/{analysis_id}",status="200"} 1
trace_http_requests_total{method="GET",route="/api/v2/orgs/{org_id}/jobs/{job_id}",status="200"} 5
trace_http_requests_total{method="GET",route="/metrics",status="200"} 5
trace_http_requests_total{method="POST",route="/api/runs",status="202"} 1
trace_http_requests_total{method="POST",route="/api/sessions",status="201"} 1
trace_http_requests_total{method="POST",route="/api/v2/orgs/{org_id}/analyses",status="202"} 1
trace_http_requests_total{method="POST",route="/api/v2/orgs/{org_id}/incidents",status="201"} 1
trace_http_requests_total{method="POST",route="/api/v2/orgs/{org_id}/jobs",status="202"} 2
# HELP trace_http_request_duration_seconds Request latency.
# TYPE trace_http_request_duration_seconds histogram
trace_http_request_duration_seconds_bucket{method="GET",route="/api/health",le="0.005"} 0
trace_http_request_duration_seconds_bucket{method="GET",route="/api/health",le="0.01"} 0
trace_http_request_duration_seconds_bucket{method="GET",route="/api/health",le="0.025"} 0
trace_http_request_duration_seconds_bucket{method="GET",route="/api/health",le="0.05"} 0
trace_http_request_duration_seconds_bucket{method="GET",route="/api/health",le="0.1"} 0
trace_http_request_duration_seconds_bucket{method="GET",route="/api/health",le="0.25"} 1
trace_http_request_duration_seconds_bucket{method="GET",route="/api/health",le="0.5"} 1
trace_http_request_duration_seconds_bucket{method="GET",route="/api/health",le="1.0"} 1
trace_http_request_duration_seconds_bucket{method="GET",route="/api/health",le="2.5"} 1
trace_http_request_duration_seconds_bucket{method="GET",route="/api/health",le="5.0"} 1
trace_http_request_duration_seconds_bucket{method="GET",route="/api/health",le="+Inf"} 1
trace_http_request_duration_seconds_sum{method="GET",route="/api/health"} 0.152071
trace_http_request_duration_seconds_count{method="GET",route="/api/health"} 1
trace_http_request_duration_seconds_bucket{method="GET",route="/api/v2/orgs/{org_id}/analyses/{analysis_id}",le="0.005"} 0
trace_http_request_duration_seconds_bucket{method="GET",route="/api/v2/orgs/{org_id}/analyses/{analysis_id}",le="0.01"} 0
trace_http_request_duration_seconds_bucket{method="GET",route="/api/v2/orgs/{org_id}/analyses/{analysis_id}",le="0.025"} 0
trace_http_request_duration_seconds_bucket{method="GET",route="/api/v2/orgs/{org_id}/analyses/{analysis_id}",le="0.05"} 1
trace_http_request_duration_seconds_bucket{method="GET",route="/api/v2/orgs/{org_id}/analyses/{analysis_id}",le="0.1"} 1
trace_http_request_duration_seconds_bucket{method="GET",route="/api/v2/orgs/{org_id}/analyses/{analysis_id}",le="0.25"} 1
trace_http_request_duration_seconds_bucket{method="GET",route="/api/v2/orgs/{org_id}/analyses/{analysis_id}",le="0.5"} 1
trace_http_request_duration_seconds_bucket{method="GET",route="/api/v2/orgs/{org_id}/analyses/{analysis_id}",le="1.0"} 1
trace_http_request_duration_seconds_bucket{method="GET",route="/api/v2/orgs/{org_id}/analyses/{analysis_id}",le="2.5"} 1
trace_http_request_duration_seconds_bucket{method="GET",route="/api/v2/orgs/{org_id}/analyses/{analysis_id}",le="5.0"} 1
trace_http_request_duration_seconds_bucket{method="GET",route="/api/v2/orgs/{org_id}/analyses/{analysis_id}",le="+Inf"} 1
trace_http_request_duration_seconds_sum{method="GET",route="/api/v2/orgs/{org_id}/analyses/{analysis_id}"} 0.035539
trace_http_request_duration_seconds_count{method="GET",route="/api/v2/orgs/{org_id}/analyses/{analysis_id}"} 1
trace_http_request_duration_seconds_bucket{method="GET",route="/api/v2/orgs/{org_id}/jobs/{job_id}",le="0.005"} 0
trace_http_request_duration_seconds_bucket{method="GET",route="/api/v2/orgs/{org_id}/jobs/{job_id}",le="0.01"} 0
trace_http_request_duration_seconds_bucket{method="GET",route="/api/v2/orgs/{org_id}/jobs/{job_id}",le="0.025"} 0
trace_http_request_duration_seconds_bucket{method="GET",route="/api/v2/orgs/{org_id}/jobs/{job_id}",le="0.05"} 4
trace_http_request_duration_seconds_bucket{method="GET",route="/api/v2/orgs/{org_id}/jobs/{job_id}",le="0.1"} 5
trace_http_request_duration_seconds_bucket{method="GET",route="/api/v2/orgs/{org_id}/jobs/{job_id}",le="0.25"} 5
trace_http_request_duration_seconds_bucket{method="GET",route="/api/v2/orgs/{org_id}/jobs/{job_id}",le="0.5"} 5
trace_http_request_duration_seconds_bucket{method="GET",route="/api/v2/orgs/{org_id}/jobs/{job_id}",le="1.0"} 5
trace_http_request_duration_seconds_bucket{method="GET",route="/api/v2/orgs/{org_id}/jobs/{job_id}",le="2.5"} 5
trace_http_request_duration_seconds_bucket{method="GET",route="/api/v2/orgs/{org_id}/jobs/{job_id}",le="5.0"} 5
trace_http_request_duration_seconds_bucket{method="GET",route="/api/v2/orgs/{org_id}/jobs/{job_id}",le="+Inf"} 5
trace_http_request_duration_seconds_sum{method="GET",route="/api/v2/orgs/{org_id}/jobs/{job_id}"} 0.207869
trace_http_request_duration_seconds_count{method="GET",route="/api/v2/orgs/{org_id}/jobs/{job_id}"} 5
trace_http_request_duration_seconds_bucket{method="GET",route="/metrics",le="0.005"} 0
trace_http_request_duration_seconds_bucket{method="GET",route="/metrics",le="0.01"} 0
trace_http_request_duration_seconds_bucket{method="GET",route="/metrics",le="0.025"} 2
trace_http_request_duration_seconds_bucket{method="GET",route="/metrics",le="0.05"} 3
trace_http_request_duration_seconds_bucket{method="GET",route="/metrics",le="0.1"} 4
trace_http_request_duration_seconds_bucket{method="GET",route="/metrics",le="0.25"} 4
trace_http_request_duration_seconds_bucket{method="GET",route="/metrics",le="0.5"} 4
trace_http_request_duration_seconds_bucket{method="GET",route="/metrics",le="1.0"} 4
trace_http_request_duration_seconds_bucket{method="GET",route="/metrics",le="2.5"} 4
trace_http_request_duration_seconds_bucket{method="GET",route="/metrics",le="5.0"} 5
trace_http_request_duration_seconds_bucket{method="GET",route="/metrics",le="+Inf"} 5
trace_http_request_duration_seconds_sum{method="GET",route="/metrics"} 2.698661
trace_http_request_duration_seconds_count{method="GET",route="/metrics"} 5
trace_http_request_duration_seconds_bucket{method="POST",route="/api/runs",le="0.005"} 0
trace_http_request_duration_seconds_bucket{method="POST",route="/api/runs",le="0.01"} 0
trace_http_request_duration_seconds_bucket{method="POST",route="/api/runs",le="0.025"} 0
trace_http_request_duration_seconds_bucket{method="POST",route="/api/runs",le="0.05"} 0
trace_http_request_duration_seconds_bucket{method="POST",route="/api/runs",le="0.1"} 1
trace_http_request_duration_seconds_bucket{method="POST",route="/api/runs",le="0.25"} 1
trace_http_request_duration_seconds_bucket{method="POST",route="/api/runs",le="0.5"} 1
trace_http_request_duration_seconds_bucket{method="POST",route="/api/runs",le="1.0"} 1
trace_http_request_duration_seconds_bucket{method="POST",route="/api/runs",le="2.5"} 1
trace_http_request_duration_seconds_bucket{method="POST",route="/api/runs",le="5.0"} 1
trace_http_request_duration_seconds_bucket{method="POST",route="/api/runs",le="+Inf"} 1
trace_http_request_duration_seconds_sum{method="POST",route="/api/runs"} 0.089597
trace_http_request_duration_seconds_count{method="POST",route="/api/runs"} 1
trace_http_request_duration_seconds_bucket{method="POST",route="/api/sessions",le="0.005"} 0
trace_http_request_duration_seconds_bucket{method="POST",route="/api/sessions",le="0.01"} 0
trace_http_request_duration_seconds_bucket{method="POST",route="/api/sessions",le="0.025"} 0
trace_http_request_duration_seconds_bucket{method="POST",route="/api/sessions",le="0.05"} 0
trace_http_request_duration_seconds_bucket{method="POST",route="/api/sessions",le="0.1"} 0
trace_http_request_duration_seconds_bucket{method="POST",route="/api/sessions",le="0.25"} 1
trace_http_request_duration_seconds_bucket{method="POST",route="/api/sessions",le="0.5"} 1
trace_http_request_duration_seconds_bucket{method="POST",route="/api/sessions",le="1.0"} 1
trace_http_request_duration_seconds_bucket{method="POST",route="/api/sessions",le="2.5"} 1
trace_http_request_duration_seconds_bucket{method="POST",route="/api/sessions",le="5.0"} 1
trace_http_request_duration_seconds_bucket{method="POST",route="/api/sessions",le="+Inf"} 1
trace_http_request_duration_seconds_sum{method="POST",route="/api/sessions"} 0.244693
trace_http_request_duration_seconds_count{method="POST",route="/api/sessions"} 1
trace_http_request_duration_seconds_bucket{method="POST",route="/api/v2/orgs/{org_id}/analyses",le="0.005"} 0
trace_http_request_duration_seconds_bucket{method="POST",route="/api/v2/orgs/{org_id}/analyses",le="0.01"} 0
trace_http_request_duration_seconds_bucket{method="POST",route="/api/v2/orgs/{org_id}/analyses",le="0.025"} 0
trace_http_request_duration_seconds_bucket{method="POST",route="/api/v2/orgs/{org_id}/analyses",le="0.05"} 0
trace_http_request_duration_seconds_bucket{method="POST",route="/api/v2/orgs/{org_id}/analyses",le="0.1"} 1
trace_http_request_duration_seconds_bucket{method="POST",route="/api/v2/orgs/{org_id}/analyses",le="0.25"} 1
trace_http_request_duration_seconds_bucket{method="POST",route="/api/v2/orgs/{org_id}/analyses",le="0.5"} 1
trace_http_request_duration_seconds_bucket{method="POST",route="/api/v2/orgs/{org_id}/analyses",le="1.0"} 1
trace_http_request_duration_seconds_bucket{method="POST",route="/api/v2/orgs/{org_id}/analyses",le="2.5"} 1
trace_http_request_duration_seconds_bucket{method="POST",route="/api/v2/orgs/{org_id}/analyses",le="5.0"} 1
trace_http_request_duration_seconds_bucket{method="POST",route="/api/v2/orgs/{org_id}/analyses",le="+Inf"} 1
trace_http_request_duration_seconds_sum{method="POST",route="/api/v2/orgs/{org_id}/analyses"} 0.077911
trace_http_request_duration_seconds_count{method="POST",route="/api/v2/orgs/{org_id}/analyses"} 1
trace_http_request_duration_seconds_bucket{method="POST",route="/api/v2/orgs/{org_id}/incidents",le="0.005"} 0
trace_http_request_duration_seconds_bucket{method="POST",route="/api/v2/orgs/{org_id}/incidents",le="0.01"} 0
trace_http_request_duration_seconds_bucket{method="POST",route="/api/v2/orgs/{org_id}/incidents",le="0.025"} 0
trace_http_request_duration_seconds_bucket{method="POST",route="/api/v2/orgs/{org_id}/incidents",le="0.05"} 0
trace_http_request_duration_seconds_bucket{method="POST",route="/api/v2/orgs/{org_id}/incidents",le="0.1"} 0
trace_http_request_duration_seconds_bucket{method="POST",route="/api/v2/orgs/{org_id}/incidents",le="0.25"} 0
trace_http_request_duration_seconds_bucket{method="POST",route="/api/v2/orgs/{org_id}/incidents",le="0.5"} 0
trace_http_request_duration_seconds_bucket{method="POST",route="/api/v2/orgs/{org_id}/incidents",le="1.0"} 1
trace_http_request_duration_seconds_bucket{method="POST",route="/api/v2/orgs/{org_id}/incidents",le="2.5"} 1
trace_http_request_duration_seconds_bucket{method="POST",route="/api/v2/orgs/{org_id}/incidents",le="5.0"} 1
trace_http_request_duration_seconds_bucket{method="POST",route="/api/v2/orgs/{org_id}/incidents",le="+Inf"} 1
trace_http_request_duration_seconds_sum{method="POST",route="/api/v2/orgs/{org_id}/incidents"} 0.588727
trace_http_request_duration_seconds_count{method="POST",route="/api/v2/orgs/{org_id}/incidents"} 1
trace_http_request_duration_seconds_bucket{method="POST",route="/api/v2/orgs/{org_id}/jobs",le="0.005"} 0
trace_http_request_duration_seconds_bucket{method="POST",route="/api/v2/orgs/{org_id}/jobs",le="0.01"} 0
trace_http_request_duration_seconds_bucket{method="POST",route="/api/v2/orgs/{org_id}/jobs",le="0.025"} 0
trace_http_request_duration_seconds_bucket{method="POST",route="/api/v2/orgs/{org_id}/jobs",le="0.05"} 1
trace_http_request_duration_seconds_bucket{method="POST",route="/api/v2/orgs/{org_id}/jobs",le="0.1"} 2
trace_http_request_duration_seconds_bucket{method="POST",route="/api/v2/orgs/{org_id}/jobs",le="0.25"} 2
trace_http_request_duration_seconds_bucket{method="POST",route="/api/v2/orgs/{org_id}/jobs",le="0.5"} 2
trace_http_request_duration_seconds_bucket{method="POST",route="/api/v2/orgs/{org_id}/jobs",le="1.0"} 2
trace_http_request_duration_seconds_bucket{method="POST",route="/api/v2/orgs/{org_id}/jobs",le="2.5"} 2
trace_http_request_duration_seconds_bucket{method="POST",route="/api/v2/orgs/{org_id}/jobs",le="5.0"} 2
trace_http_request_duration_seconds_bucket{method="POST",route="/api/v2/orgs/{org_id}/jobs",le="+Inf"} 2
trace_http_request_duration_seconds_sum{method="POST",route="/api/v2/orgs/{org_id}/jobs"} 0.099765
trace_http_request_duration_seconds_count{method="POST",route="/api/v2/orgs/{org_id}/jobs"} 2
# HELP trace_decision_approvals_total Decision approval attempts by outcome.
# TYPE trace_decision_approvals_total counter
# HELP trace_demo_run_duration_seconds Demo (v1) runs executed in this API process: wall time by mode and final status.
# TYPE trace_demo_run_duration_seconds histogram
trace_demo_run_duration_seconds_bucket{mode="DETERMINISTIC",status="COMPLETED",le="0.05"} 0
trace_demo_run_duration_seconds_bucket{mode="DETERMINISTIC",status="COMPLETED",le="0.1"} 0
trace_demo_run_duration_seconds_bucket{mode="DETERMINISTIC",status="COMPLETED",le="0.25"} 0
trace_demo_run_duration_seconds_bucket{mode="DETERMINISTIC",status="COMPLETED",le="0.5"} 0
trace_demo_run_duration_seconds_bucket{mode="DETERMINISTIC",status="COMPLETED",le="1.0"} 0
trace_demo_run_duration_seconds_bucket{mode="DETERMINISTIC",status="COMPLETED",le="2.5"} 1
trace_demo_run_duration_seconds_bucket{mode="DETERMINISTIC",status="COMPLETED",le="5.0"} 1
trace_demo_run_duration_seconds_bucket{mode="DETERMINISTIC",status="COMPLETED",le="10.0"} 1
trace_demo_run_duration_seconds_bucket{mode="DETERMINISTIC",status="COMPLETED",le="30.0"} 1
trace_demo_run_duration_seconds_bucket{mode="DETERMINISTIC",status="COMPLETED",le="60.0"} 1
trace_demo_run_duration_seconds_bucket{mode="DETERMINISTIC",status="COMPLETED",le="120.0"} 1
trace_demo_run_duration_seconds_bucket{mode="DETERMINISTIC",status="COMPLETED",le="300.0"} 1
trace_demo_run_duration_seconds_bucket{mode="DETERMINISTIC",status="COMPLETED",le="600.0"} 1
trace_demo_run_duration_seconds_bucket{mode="DETERMINISTIC",status="COMPLETED",le="+Inf"} 1
trace_demo_run_duration_seconds_sum{mode="DETERMINISTIC",status="COMPLETED"} 1.148581
trace_demo_run_duration_seconds_count{mode="DETERMINISTIC",status="COMPLETED"} 1
# HELP trace_demo_runs_active Demo runs not yet finished.
# TYPE trace_demo_runs_active gauge
trace_demo_runs_active 0
# HELP trace_llm_calls_reserved_today LLM calls reserved today (UTC) against the daily cap (demo store).
# TYPE trace_llm_calls_reserved_today gauge
trace_llm_calls_reserved_today 0
# HELP trace_llm_daily_call_limit Configured daily LLM call cap (TRACE_DAILY_LLM_CALL_LIMIT; 0 = no LLM calls).
# TYPE trace_llm_daily_call_limit gauge
trace_llm_daily_call_limit 0
# HELP trace_sse_streams Open job event streams in this API process.
# TYPE trace_sse_streams gauge
trace_sse_streams 0
# HELP trace_jobs Jobs by queue and status (all tenants, from PostgreSQL).
# TYPE trace_jobs gauge
trace_jobs{queue="cpu",status="failed"} 1
trace_jobs{queue="cpu",status="succeeded"} 2
# HELP trace_job_oldest_queued_seconds Age since creation of the oldest queued job per queue (includes retry backoff).
# TYPE trace_job_oldest_queued_seconds gauge
# HELP trace_job_detail_metrics_available 1 if the database offers per-kind and lease metrics (trace_job_metrics()).
# TYPE trace_job_detail_metrics_available gauge
trace_job_detail_metrics_available 0
# HELP trace_db_pool_connections Connections of this process's database pool.
# TYPE trace_db_pool_connections gauge
trace_db_pool_connections{state="checked_out"} 0
trace_db_pool_connections{state="idle"} 1
trace_db_pool_connections{state="size"} 10
# HELP trace_job_metrics_up 1 if job metrics were read from PostgreSQL.
# TYPE trace_job_metrics_up gauge
trace_job_metrics_up 1
```

### Worker `cpu` (`worker-cpu:9101/metrics`)

```text
# HELP trace_worker_start_time_seconds Unix time this worker process started.
# TYPE trace_worker_start_time_seconds gauge
trace_worker_start_time_seconds{queue="cpu"} 1796508697.128975
# HELP trace_worker_last_poll_timestamp_seconds Unix time of this worker's last completed poll of its queue.
# TYPE trace_worker_last_poll_timestamp_seconds gauge
trace_worker_last_poll_timestamp_seconds{queue="cpu"} 1796508791.3731747
# HELP trace_worker_busy 1 while this worker runs a job, else 0.
# TYPE trace_worker_busy gauge
trace_worker_busy{queue="cpu"} 0
# HELP trace_worker_claims_total Jobs claimed by this worker.
# TYPE trace_worker_claims_total counter
trace_worker_claims_total{queue="cpu",kind="analysis.n1_scan"} 0
trace_worker_claims_total{queue="cpu",kind="analysis.recover"} 1
trace_worker_claims_total{queue="cpu",kind="analysis.robustness"} 0
trace_worker_claims_total{queue="cpu",kind="import.validate"} 0
trace_worker_claims_total{queue="cpu",kind="smoke.echo"} 2
trace_worker_claims_total{queue="cpu",kind="snapshot.compile"} 0
# HELP trace_worker_jobs_finished_total Job attempts finished by this worker, by outcome (retried = back to queued with backoff; lease_lost = fenced out after the lease expired).
# TYPE trace_worker_jobs_finished_total counter
trace_worker_jobs_finished_total{queue="cpu",kind="analysis.n1_scan",outcome="cancelled"} 0
trace_worker_jobs_finished_total{queue="cpu",kind="analysis.n1_scan",outcome="failed"} 0
trace_worker_jobs_finished_total{queue="cpu",kind="analysis.n1_scan",outcome="lease_lost"} 0
trace_worker_jobs_finished_total{queue="cpu",kind="analysis.n1_scan",outcome="retried"} 0
trace_worker_jobs_finished_total{queue="cpu",kind="analysis.n1_scan",outcome="succeeded"} 0
trace_worker_jobs_finished_total{queue="cpu",kind="analysis.recover",outcome="cancelled"} 0
trace_worker_jobs_finished_total{queue="cpu",kind="analysis.recover",outcome="failed"} 0
trace_worker_jobs_finished_total{queue="cpu",kind="analysis.recover",outcome="lease_lost"} 0
trace_worker_jobs_finished_total{queue="cpu",kind="analysis.recover",outcome="retried"} 0
trace_worker_jobs_finished_total{queue="cpu",kind="analysis.recover",outcome="succeeded"} 1
trace_worker_jobs_finished_total{queue="cpu",kind="analysis.robustness",outcome="cancelled"} 0
trace_worker_jobs_finished_total{queue="cpu",kind="analysis.robustness",outcome="failed"} 0
trace_worker_jobs_finished_total{queue="cpu",kind="analysis.robustness",outcome="lease_lost"} 0
trace_worker_jobs_finished_total{queue="cpu",kind="analysis.robustness",outcome="retried"} 0
trace_worker_jobs_finished_total{queue="cpu",kind="analysis.robustness",outcome="succeeded"} 0
trace_worker_jobs_finished_total{queue="cpu",kind="import.validate",outcome="cancelled"} 0
trace_worker_jobs_finished_total{queue="cpu",kind="import.validate",outcome="failed"} 0
trace_worker_jobs_finished_total{queue="cpu",kind="import.validate",outcome="lease_lost"} 0
trace_worker_jobs_finished_total{queue="cpu",kind="import.validate",outcome="retried"} 0
trace_worker_jobs_finished_total{queue="cpu",kind="import.validate",outcome="succeeded"} 0
trace_worker_jobs_finished_total{queue="cpu",kind="smoke.echo",outcome="cancelled"} 0
trace_worker_jobs_finished_total{queue="cpu",kind="smoke.echo",outcome="failed"} 1
trace_worker_jobs_finished_total{queue="cpu",kind="smoke.echo",outcome="lease_lost"} 0
trace_worker_jobs_finished_total{queue="cpu",kind="smoke.echo",outcome="retried"} 0
trace_worker_jobs_finished_total{queue="cpu",kind="smoke.echo",outcome="succeeded"} 1
trace_worker_jobs_finished_total{queue="cpu",kind="snapshot.compile",outcome="cancelled"} 0
trace_worker_jobs_finished_total{queue="cpu",kind="snapshot.compile",outcome="failed"} 0
trace_worker_jobs_finished_total{queue="cpu",kind="snapshot.compile",outcome="lease_lost"} 0
trace_worker_jobs_finished_total{queue="cpu",kind="snapshot.compile",outcome="retried"} 0
trace_worker_jobs_finished_total{queue="cpu",kind="snapshot.compile",outcome="succeeded"} 0
# HELP trace_worker_job_duration_seconds Wall time of one job attempt in this worker (claim to final write).
# TYPE trace_worker_job_duration_seconds histogram
trace_worker_job_duration_seconds_bucket{queue="cpu",kind="analysis.n1_scan",le="0.05"} 0
trace_worker_job_duration_seconds_bucket{queue="cpu",kind="analysis.n1_scan",le="0.1"} 0
trace_worker_job_duration_seconds_bucket{queue="cpu",kind="analysis.n1_scan",le="0.25"} 0
trace_worker_job_duration_seconds_bucket{queue="cpu",kind="analysis.n1_scan",le="0.5"} 0
trace_worker_job_duration_seconds_bucket{queue="cpu",kind="analysis.n1_scan",le="1.0"} 0
trace_worker_job_duration_seconds_bucket{queue="cpu",kind="analysis.n1_scan",le="2.5"} 0
trace_worker_job_duration_seconds_bucket{queue="cpu",kind="analysis.n1_scan",le="5.0"} 0
trace_worker_job_duration_seconds_bucket{queue="cpu",kind="analysis.n1_scan",le="10.0"} 0
trace_worker_job_duration_seconds_bucket{queue="cpu",kind="analysis.n1_scan",le="30.0"} 0
trace_worker_job_duration_seconds_bucket{queue="cpu",kind="analysis.n1_scan",le="60.0"} 0
trace_worker_job_duration_seconds_bucket{queue="cpu",kind="analysis.n1_scan",le="120.0"} 0
trace_worker_job_duration_seconds_bucket{queue="cpu",kind="analysis.n1_scan",le="300.0"} 0
trace_worker_job_duration_seconds_bucket{queue="cpu",kind="analysis.n1_scan",le="600.0"} 0
trace_worker_job_duration_seconds_bucket{queue="cpu",kind="analysis.n1_scan",le="+Inf"} 0
trace_worker_job_duration_seconds_sum{queue="cpu",kind="analysis.n1_scan"} 0.000000
trace_worker_job_duration_seconds_count{queue="cpu",kind="analysis.n1_scan"} 0
trace_worker_job_duration_seconds_bucket{queue="cpu",kind="analysis.recover",le="0.05"} 0
trace_worker_job_duration_seconds_bucket{queue="cpu",kind="analysis.recover",le="0.1"} 0
trace_worker_job_duration_seconds_bucket{queue="cpu",kind="analysis.recover",le="0.25"} 0
trace_worker_job_duration_seconds_bucket{queue="cpu",kind="analysis.recover",le="0.5"} 0
trace_worker_job_duration_seconds_bucket{queue="cpu",kind="analysis.recover",le="1.0"} 1
trace_worker_job_duration_seconds_bucket{queue="cpu",kind="analysis.recover",le="2.5"} 1
trace_worker_job_duration_seconds_bucket{queue="cpu",kind="analysis.recover",le="5.0"} 1
trace_worker_job_duration_seconds_bucket{queue="cpu",kind="analysis.recover",le="10.0"} 1
trace_worker_job_duration_seconds_bucket{queue="cpu",kind="analysis.recover",le="30.0"} 1
trace_worker_job_duration_seconds_bucket{queue="cpu",kind="analysis.recover",le="60.0"} 1
trace_worker_job_duration_seconds_bucket{queue="cpu",kind="analysis.recover",le="120.0"} 1
trace_worker_job_duration_seconds_bucket{queue="cpu",kind="analysis.recover",le="300.0"} 1
trace_worker_job_duration_seconds_bucket{queue="cpu",kind="analysis.recover",le="600.0"} 1
trace_worker_job_duration_seconds_bucket{queue="cpu",kind="analysis.recover",le="+Inf"} 1
trace_worker_job_duration_seconds_sum{queue="cpu",kind="analysis.recover"} 0.958809
trace_worker_job_duration_seconds_count{queue="cpu",kind="analysis.recover"} 1
trace_worker_job_duration_seconds_bucket{queue="cpu",kind="analysis.robustness",le="0.05"} 0
trace_worker_job_duration_seconds_bucket{queue="cpu",kind="analysis.robustness",le="0.1"} 0
trace_worker_job_duration_seconds_bucket{queue="cpu",kind="analysis.robustness",le="0.25"} 0
trace_worker_job_duration_seconds_bucket{queue="cpu",kind="analysis.robustness",le="0.5"} 0
trace_worker_job_duration_seconds_bucket{queue="cpu",kind="analysis.robustness",le="1.0"} 0
trace_worker_job_duration_seconds_bucket{queue="cpu",kind="analysis.robustness",le="2.5"} 0
trace_worker_job_duration_seconds_bucket{queue="cpu",kind="analysis.robustness",le="5.0"} 0
trace_worker_job_duration_seconds_bucket{queue="cpu",kind="analysis.robustness",le="10.0"} 0
trace_worker_job_duration_seconds_bucket{queue="cpu",kind="analysis.robustness",le="30.0"} 0
trace_worker_job_duration_seconds_bucket{queue="cpu",kind="analysis.robustness",le="60.0"} 0
trace_worker_job_duration_seconds_bucket{queue="cpu",kind="analysis.robustness",le="120.0"} 0
trace_worker_job_duration_seconds_bucket{queue="cpu",kind="analysis.robustness",le="300.0"} 0
trace_worker_job_duration_seconds_bucket{queue="cpu",kind="analysis.robustness",le="600.0"} 0
trace_worker_job_duration_seconds_bucket{queue="cpu",kind="analysis.robustness",le="+Inf"} 0
trace_worker_job_duration_seconds_sum{queue="cpu",kind="analysis.robustness"} 0.000000
trace_worker_job_duration_seconds_count{queue="cpu",kind="analysis.robustness"} 0
trace_worker_job_duration_seconds_bucket{queue="cpu",kind="import.validate",le="0.05"} 0
trace_worker_job_duration_seconds_bucket{queue="cpu",kind="import.validate",le="0.1"} 0
trace_worker_job_duration_seconds_bucket{queue="cpu",kind="import.validate",le="0.25"} 0
trace_worker_job_duration_seconds_bucket{queue="cpu",kind="import.validate",le="0.5"} 0
trace_worker_job_duration_seconds_bucket{queue="cpu",kind="import.validate",le="1.0"} 0
trace_worker_job_duration_seconds_bucket{queue="cpu",kind="import.validate",le="2.5"} 0
trace_worker_job_duration_seconds_bucket{queue="cpu",kind="import.validate",le="5.0"} 0
trace_worker_job_duration_seconds_bucket{queue="cpu",kind="import.validate",le="10.0"} 0
trace_worker_job_duration_seconds_bucket{queue="cpu",kind="import.validate",le="30.0"} 0
trace_worker_job_duration_seconds_bucket{queue="cpu",kind="import.validate",le="60.0"} 0
trace_worker_job_duration_seconds_bucket{queue="cpu",kind="import.validate",le="120.0"} 0
trace_worker_job_duration_seconds_bucket{queue="cpu",kind="import.validate",le="300.0"} 0
trace_worker_job_duration_seconds_bucket{queue="cpu",kind="import.validate",le="600.0"} 0
trace_worker_job_duration_seconds_bucket{queue="cpu",kind="import.validate",le="+Inf"} 0
trace_worker_job_duration_seconds_sum{queue="cpu",kind="import.validate"} 0.000000
trace_worker_job_duration_seconds_count{queue="cpu",kind="import.validate"} 0
trace_worker_job_duration_seconds_bucket{queue="cpu",kind="smoke.echo",le="0.05"} 2
trace_worker_job_duration_seconds_bucket{queue="cpu",kind="smoke.echo",le="0.1"} 2
trace_worker_job_duration_seconds_bucket{queue="cpu",kind="smoke.echo",le="0.25"} 2
trace_worker_job_duration_seconds_bucket{queue="cpu",kind="smoke.echo",le="0.5"} 2
trace_worker_job_duration_seconds_bucket{queue="cpu",kind="smoke.echo",le="1.0"} 2
trace_worker_job_duration_seconds_bucket{queue="cpu",kind="smoke.echo",le="2.5"} 2
trace_worker_job_duration_seconds_bucket{queue="cpu",kind="smoke.echo",le="5.0"} 2
trace_worker_job_duration_seconds_bucket{queue="cpu",kind="smoke.echo",le="10.0"} 2
trace_worker_job_duration_seconds_bucket{queue="cpu",kind="smoke.echo",le="30.0"} 2
trace_worker_job_duration_seconds_bucket{queue="cpu",kind="smoke.echo",le="60.0"} 2
trace_worker_job_duration_seconds_bucket{queue="cpu",kind="smoke.echo",le="120.0"} 2
trace_worker_job_duration_seconds_bucket{queue="cpu",kind="smoke.echo",le="300.0"} 2
trace_worker_job_duration_seconds_bucket{queue="cpu",kind="smoke.echo",le="600.0"} 2
trace_worker_job_duration_seconds_bucket{queue="cpu",kind="smoke.echo",le="+Inf"} 2
trace_worker_job_duration_seconds_sum{queue="cpu",kind="smoke.echo"} 0.075068
trace_worker_job_duration_seconds_count{queue="cpu",kind="smoke.echo"} 2
trace_worker_job_duration_seconds_bucket{queue="cpu",kind="snapshot.compile",le="0.05"} 0
trace_worker_job_duration_seconds_bucket{queue="cpu",kind="snapshot.compile",le="0.1"} 0
trace_worker_job_duration_seconds_bucket{queue="cpu",kind="snapshot.compile",le="0.25"} 0
trace_worker_job_duration_seconds_bucket{queue="cpu",kind="snapshot.compile",le="0.5"} 0
trace_worker_job_duration_seconds_bucket{queue="cpu",kind="snapshot.compile",le="1.0"} 0
trace_worker_job_duration_seconds_bucket{queue="cpu",kind="snapshot.compile",le="2.5"} 0
trace_worker_job_duration_seconds_bucket{queue="cpu",kind="snapshot.compile",le="5.0"} 0
trace_worker_job_duration_seconds_bucket{queue="cpu",kind="snapshot.compile",le="10.0"} 0
trace_worker_job_duration_seconds_bucket{queue="cpu",kind="snapshot.compile",le="30.0"} 0
trace_worker_job_duration_seconds_bucket{queue="cpu",kind="snapshot.compile",le="60.0"} 0
trace_worker_job_duration_seconds_bucket{queue="cpu",kind="snapshot.compile",le="120.0"} 0
trace_worker_job_duration_seconds_bucket{queue="cpu",kind="snapshot.compile",le="300.0"} 0
trace_worker_job_duration_seconds_bucket{queue="cpu",kind="snapshot.compile",le="600.0"} 0
trace_worker_job_duration_seconds_bucket{queue="cpu",kind="snapshot.compile",le="+Inf"} 0
trace_worker_job_duration_seconds_sum{queue="cpu",kind="snapshot.compile"} 0.000000
trace_worker_job_duration_seconds_count{queue="cpu",kind="snapshot.compile"} 0
# HELP trace_worker_queue_wait_seconds Time a job was claimable before this worker claimed it (claim time - max(created_at, run_after)).
# TYPE trace_worker_queue_wait_seconds histogram
trace_worker_queue_wait_seconds_bucket{queue="cpu",kind="analysis.n1_scan",le="0.05"} 0
trace_worker_queue_wait_seconds_bucket{queue="cpu",kind="analysis.n1_scan",le="0.1"} 0
trace_worker_queue_wait_seconds_bucket{queue="cpu",kind="analysis.n1_scan",le="0.25"} 0
trace_worker_queue_wait_seconds_bucket{queue="cpu",kind="analysis.n1_scan",le="0.5"} 0
trace_worker_queue_wait_seconds_bucket{queue="cpu",kind="analysis.n1_scan",le="1.0"} 0
trace_worker_queue_wait_seconds_bucket{queue="cpu",kind="analysis.n1_scan",le="2.5"} 0
trace_worker_queue_wait_seconds_bucket{queue="cpu",kind="analysis.n1_scan",le="5.0"} 0
trace_worker_queue_wait_seconds_bucket{queue="cpu",kind="analysis.n1_scan",le="10.0"} 0
trace_worker_queue_wait_seconds_bucket{queue="cpu",kind="analysis.n1_scan",le="30.0"} 0
trace_worker_queue_wait_seconds_bucket{queue="cpu",kind="analysis.n1_scan",le="60.0"} 0
trace_worker_queue_wait_seconds_bucket{queue="cpu",kind="analysis.n1_scan",le="120.0"} 0
trace_worker_queue_wait_seconds_bucket{queue="cpu",kind="analysis.n1_scan",le="300.0"} 0
trace_worker_queue_wait_seconds_bucket{queue="cpu",kind="analysis.n1_scan",le="600.0"} 0
trace_worker_queue_wait_seconds_bucket{queue="cpu",kind="analysis.n1_scan",le="+Inf"} 0
trace_worker_queue_wait_seconds_sum{queue="cpu",kind="analysis.n1_scan"} 0.000000
trace_worker_queue_wait_seconds_count{queue="cpu",kind="analysis.n1_scan"} 0
trace_worker_queue_wait_seconds_bucket{queue="cpu",kind="analysis.recover",le="0.05"} 0
trace_worker_queue_wait_seconds_bucket{queue="cpu",kind="analysis.recover",le="0.1"} 0
trace_worker_queue_wait_seconds_bucket{queue="cpu",kind="analysis.recover",le="0.25"} 0
trace_worker_queue_wait_seconds_bucket{queue="cpu",kind="analysis.recover",le="0.5"} 1
trace_worker_queue_wait_seconds_bucket{queue="cpu",kind="analysis.recover",le="1.0"} 1
trace_worker_queue_wait_seconds_bucket{queue="cpu",kind="analysis.recover",le="2.5"} 1
trace_worker_queue_wait_seconds_bucket{queue="cpu",kind="analysis.recover",le="5.0"} 1
trace_worker_queue_wait_seconds_bucket{queue="cpu",kind="analysis.recover",le="10.0"} 1
trace_worker_queue_wait_seconds_bucket{queue="cpu",kind="analysis.recover",le="30.0"} 1
trace_worker_queue_wait_seconds_bucket{queue="cpu",kind="analysis.recover",le="60.0"} 1
trace_worker_queue_wait_seconds_bucket{queue="cpu",kind="analysis.recover",le="120.0"} 1
trace_worker_queue_wait_seconds_bucket{queue="cpu",kind="analysis.recover",le="300.0"} 1
trace_worker_queue_wait_seconds_bucket{queue="cpu",kind="analysis.recover",le="600.0"} 1
trace_worker_queue_wait_seconds_bucket{queue="cpu",kind="analysis.recover",le="+Inf"} 1
trace_worker_queue_wait_seconds_sum{queue="cpu",kind="analysis.recover"} 0.281956
trace_worker_queue_wait_seconds_count{queue="cpu",kind="analysis.recover"} 1
trace_worker_queue_wait_seconds_bucket{queue="cpu",kind="analysis.robustness",le="0.05"} 0
trace_worker_queue_wait_seconds_bucket{queue="cpu",kind="analysis.robustness",le="0.1"} 0
trace_worker_queue_wait_seconds_bucket{queue="cpu",kind="analysis.robustness",le="0.25"} 0
trace_worker_queue_wait_seconds_bucket{queue="cpu",kind="analysis.robustness",le="0.5"} 0
trace_worker_queue_wait_seconds_bucket{queue="cpu",kind="analysis.robustness",le="1.0"} 0
trace_worker_queue_wait_seconds_bucket{queue="cpu",kind="analysis.robustness",le="2.5"} 0
trace_worker_queue_wait_seconds_bucket{queue="cpu",kind="analysis.robustness",le="5.0"} 0
trace_worker_queue_wait_seconds_bucket{queue="cpu",kind="analysis.robustness",le="10.0"} 0
trace_worker_queue_wait_seconds_bucket{queue="cpu",kind="analysis.robustness",le="30.0"} 0
trace_worker_queue_wait_seconds_bucket{queue="cpu",kind="analysis.robustness",le="60.0"} 0
trace_worker_queue_wait_seconds_bucket{queue="cpu",kind="analysis.robustness",le="120.0"} 0
trace_worker_queue_wait_seconds_bucket{queue="cpu",kind="analysis.robustness",le="300.0"} 0
trace_worker_queue_wait_seconds_bucket{queue="cpu",kind="analysis.robustness",le="600.0"} 0
trace_worker_queue_wait_seconds_bucket{queue="cpu",kind="analysis.robustness",le="+Inf"} 0
trace_worker_queue_wait_seconds_sum{queue="cpu",kind="analysis.robustness"} 0.000000
trace_worker_queue_wait_seconds_count{queue="cpu",kind="analysis.robustness"} 0
trace_worker_queue_wait_seconds_bucket{queue="cpu",kind="import.validate",le="0.05"} 0
trace_worker_queue_wait_seconds_bucket{queue="cpu",kind="import.validate",le="0.1"} 0
trace_worker_queue_wait_seconds_bucket{queue="cpu",kind="import.validate",le="0.25"} 0
trace_worker_queue_wait_seconds_bucket{queue="cpu",kind="import.validate",le="0.5"} 0
trace_worker_queue_wait_seconds_bucket{queue="cpu",kind="import.validate",le="1.0"} 0
trace_worker_queue_wait_seconds_bucket{queue="cpu",kind="import.validate",le="2.5"} 0
trace_worker_queue_wait_seconds_bucket{queue="cpu",kind="import.validate",le="5.0"} 0
trace_worker_queue_wait_seconds_bucket{queue="cpu",kind="import.validate",le="10.0"} 0
trace_worker_queue_wait_seconds_bucket{queue="cpu",kind="import.validate",le="30.0"} 0
trace_worker_queue_wait_seconds_bucket{queue="cpu",kind="import.validate",le="60.0"} 0
trace_worker_queue_wait_seconds_bucket{queue="cpu",kind="import.validate",le="120.0"} 0
trace_worker_queue_wait_seconds_bucket{queue="cpu",kind="import.validate",le="300.0"} 0
trace_worker_queue_wait_seconds_bucket{queue="cpu",kind="import.validate",le="600.0"} 0
trace_worker_queue_wait_seconds_bucket{queue="cpu",kind="import.validate",le="+Inf"} 0
trace_worker_queue_wait_seconds_sum{queue="cpu",kind="import.validate"} 0.000000
trace_worker_queue_wait_seconds_count{queue="cpu",kind="import.validate"} 0
trace_worker_queue_wait_seconds_bucket{queue="cpu",kind="smoke.echo",le="0.05"} 0
trace_worker_queue_wait_seconds_bucket{queue="cpu",kind="smoke.echo",le="0.1"} 0
trace_worker_queue_wait_seconds_bucket{queue="cpu",kind="smoke.echo",le="0.25"} 0
trace_worker_queue_wait_seconds_bucket{queue="cpu",kind="smoke.echo",le="0.5"} 0
trace_worker_queue_wait_seconds_bucket{queue="cpu",kind="smoke.echo",le="1.0"} 0
trace_worker_queue_wait_seconds_bucket{queue="cpu",kind="smoke.echo",le="2.5"} 2
trace_worker_queue_wait_seconds_bucket{queue="cpu",kind="smoke.echo",le="5.0"} 2
trace_worker_queue_wait_seconds_bucket{queue="cpu",kind="smoke.echo",le="10.0"} 2
trace_worker_queue_wait_seconds_bucket{queue="cpu",kind="smoke.echo",le="30.0"} 2
trace_worker_queue_wait_seconds_bucket{queue="cpu",kind="smoke.echo",le="60.0"} 2
trace_worker_queue_wait_seconds_bucket{queue="cpu",kind="smoke.echo",le="120.0"} 2
trace_worker_queue_wait_seconds_bucket{queue="cpu",kind="smoke.echo",le="300.0"} 2
trace_worker_queue_wait_seconds_bucket{queue="cpu",kind="smoke.echo",le="600.0"} 2
trace_worker_queue_wait_seconds_bucket{queue="cpu",kind="smoke.echo",le="+Inf"} 2
trace_worker_queue_wait_seconds_sum{queue="cpu",kind="smoke.echo"} 2.293872
trace_worker_queue_wait_seconds_count{queue="cpu",kind="smoke.echo"} 2
trace_worker_queue_wait_seconds_bucket{queue="cpu",kind="snapshot.compile",le="0.05"} 0
trace_worker_queue_wait_seconds_bucket{queue="cpu",kind="snapshot.compile",le="0.1"} 0
trace_worker_queue_wait_seconds_bucket{queue="cpu",kind="snapshot.compile",le="0.25"} 0
trace_worker_queue_wait_seconds_bucket{queue="cpu",kind="snapshot.compile",le="0.5"} 0
trace_worker_queue_wait_seconds_bucket{queue="cpu",kind="snapshot.compile",le="1.0"} 0
trace_worker_queue_wait_seconds_bucket{queue="cpu",kind="snapshot.compile",le="2.5"} 0
trace_worker_queue_wait_seconds_bucket{queue="cpu",kind="snapshot.compile",le="5.0"} 0
trace_worker_queue_wait_seconds_bucket{queue="cpu",kind="snapshot.compile",le="10.0"} 0
trace_worker_queue_wait_seconds_bucket{queue="cpu",kind="snapshot.compile",le="30.0"} 0
trace_worker_queue_wait_seconds_bucket{queue="cpu",kind="snapshot.compile",le="60.0"} 0
trace_worker_queue_wait_seconds_bucket{queue="cpu",kind="snapshot.compile",le="120.0"} 0
trace_worker_queue_wait_seconds_bucket{queue="cpu",kind="snapshot.compile",le="300.0"} 0
trace_worker_queue_wait_seconds_bucket{queue="cpu",kind="snapshot.compile",le="600.0"} 0
trace_worker_queue_wait_seconds_bucket{queue="cpu",kind="snapshot.compile",le="+Inf"} 0
trace_worker_queue_wait_seconds_sum{queue="cpu",kind="snapshot.compile"} 0.000000
trace_worker_queue_wait_seconds_count{queue="cpu",kind="snapshot.compile"} 0
# HELP trace_worker_heartbeats_total Lease renewals attempted by this worker, by result.
# TYPE trace_worker_heartbeats_total counter
trace_worker_heartbeats_total{queue="cpu",result="error"} 0
trace_worker_heartbeats_total{queue="cpu",result="lease_lost"} 0
trace_worker_heartbeats_total{queue="cpu",result="ok"} 0
# HELP trace_worker_expired_leases_recovered_total Expired leases this worker's reaper re-queued, cancelled or failed.
# TYPE trace_worker_expired_leases_recovered_total counter
trace_worker_expired_leases_recovered_total{queue="cpu"} 0
# HELP trace_worker_db_errors_total Polls that failed because the database was unavailable.
# TYPE trace_worker_db_errors_total counter
trace_worker_db_errors_total{queue="cpu"} 0
# HELP trace_analysis_recover_seconds analysis.recover handler time (engine evaluations, search and ranking; excludes the final database write), by result.
# TYPE trace_analysis_recover_seconds histogram
trace_analysis_recover_seconds_bucket{result="cancelled",le="0.05"} 0
trace_analysis_recover_seconds_bucket{result="cancelled",le="0.1"} 0
trace_analysis_recover_seconds_bucket{result="cancelled",le="0.25"} 0
trace_analysis_recover_seconds_bucket{result="cancelled",le="0.5"} 0
trace_analysis_recover_seconds_bucket{result="cancelled",le="1.0"} 0
trace_analysis_recover_seconds_bucket{result="cancelled",le="2.5"} 0
trace_analysis_recover_seconds_bucket{result="cancelled",le="5.0"} 0
trace_analysis_recover_seconds_bucket{result="cancelled",le="10.0"} 0
trace_analysis_recover_seconds_bucket{result="cancelled",le="30.0"} 0
trace_analysis_recover_seconds_bucket{result="cancelled",le="60.0"} 0
trace_analysis_recover_seconds_bucket{result="cancelled",le="120.0"} 0
trace_analysis_recover_seconds_bucket{result="cancelled",le="300.0"} 0
trace_analysis_recover_seconds_bucket{result="cancelled",le="600.0"} 0
trace_analysis_recover_seconds_bucket{result="cancelled",le="+Inf"} 0
trace_analysis_recover_seconds_sum{result="cancelled"} 0.000000
trace_analysis_recover_seconds_count{result="cancelled"} 0
trace_analysis_recover_seconds_bucket{result="error",le="0.05"} 0
trace_analysis_recover_seconds_bucket{result="error",le="0.1"} 0
trace_analysis_recover_seconds_bucket{result="error",le="0.25"} 0
trace_analysis_recover_seconds_bucket{result="error",le="0.5"} 0
trace_analysis_recover_seconds_bucket{result="error",le="1.0"} 0
trace_analysis_recover_seconds_bucket{result="error",le="2.5"} 0
trace_analysis_recover_seconds_bucket{result="error",le="5.0"} 0
trace_analysis_recover_seconds_bucket{result="error",le="10.0"} 0
trace_analysis_recover_seconds_bucket{result="error",le="30.0"} 0
trace_analysis_recover_seconds_bucket{result="error",le="60.0"} 0
trace_analysis_recover_seconds_bucket{result="error",le="120.0"} 0
trace_analysis_recover_seconds_bucket{result="error",le="300.0"} 0
trace_analysis_recover_seconds_bucket{result="error",le="600.0"} 0
trace_analysis_recover_seconds_bucket{result="error",le="+Inf"} 0
trace_analysis_recover_seconds_sum{result="error"} 0.000000
trace_analysis_recover_seconds_count{result="error"} 0
trace_analysis_recover_seconds_bucket{result="feasible_found",le="0.05"} 0
trace_analysis_recover_seconds_bucket{result="feasible_found",le="0.1"} 0
trace_analysis_recover_seconds_bucket{result="feasible_found",le="0.25"} 0
trace_analysis_recover_seconds_bucket{result="feasible_found",le="0.5"} 0
trace_analysis_recover_seconds_bucket{result="feasible_found",le="1.0"} 1
trace_analysis_recover_seconds_bucket{result="feasible_found",le="2.5"} 1
trace_analysis_recover_seconds_bucket{result="feasible_found",le="5.0"} 1
trace_analysis_recover_seconds_bucket{result="feasible_found",le="10.0"} 1
trace_analysis_recover_seconds_bucket{result="feasible_found",le="30.0"} 1
trace_analysis_recover_seconds_bucket{result="feasible_found",le="60.0"} 1
trace_analysis_recover_seconds_bucket{result="feasible_found",le="120.0"} 1
trace_analysis_recover_seconds_bucket{result="feasible_found",le="300.0"} 1
trace_analysis_recover_seconds_bucket{result="feasible_found",le="600.0"} 1
trace_analysis_recover_seconds_bucket{result="feasible_found",le="+Inf"} 1
trace_analysis_recover_seconds_sum{result="feasible_found"} 0.906262
trace_analysis_recover_seconds_count{result="feasible_found"} 1
trace_analysis_recover_seconds_bucket{result="no_feasible",le="0.05"} 0
trace_analysis_recover_seconds_bucket{result="no_feasible",le="0.1"} 0
trace_analysis_recover_seconds_bucket{result="no_feasible",le="0.25"} 0
trace_analysis_recover_seconds_bucket{result="no_feasible",le="0.5"} 0
trace_analysis_recover_seconds_bucket{result="no_feasible",le="1.0"} 0
trace_analysis_recover_seconds_bucket{result="no_feasible",le="2.5"} 0
trace_analysis_recover_seconds_bucket{result="no_feasible",le="5.0"} 0
trace_analysis_recover_seconds_bucket{result="no_feasible",le="10.0"} 0
trace_analysis_recover_seconds_bucket{result="no_feasible",le="30.0"} 0
trace_analysis_recover_seconds_bucket{result="no_feasible",le="60.0"} 0
trace_analysis_recover_seconds_bucket{result="no_feasible",le="120.0"} 0
trace_analysis_recover_seconds_bucket{result="no_feasible",le="300.0"} 0
trace_analysis_recover_seconds_bucket{result="no_feasible",le="600.0"} 0
trace_analysis_recover_seconds_bucket{result="no_feasible",le="+Inf"} 0
trace_analysis_recover_seconds_sum{result="no_feasible"} 0.000000
trace_analysis_recover_seconds_count{result="no_feasible"} 0
# HELP trace_analysis_engine_evaluations_total Deterministic engine evaluations spent by analysis.recover in this worker.
# TYPE trace_analysis_engine_evaluations_total counter
trace_analysis_engine_evaluations_total 102
# HELP trace_db_pool_connections Connections of this process's database pool.
# TYPE trace_db_pool_connections gauge
trace_db_pool_connections{state="checked_out"} 0
trace_db_pool_connections{state="idle"} 1
trace_db_pool_connections{state="size"} 2
```

### Worker `io` (`worker-io:9101/metrics`)

```text
# HELP trace_worker_start_time_seconds Unix time this worker process started.
# TYPE trace_worker_start_time_seconds gauge
trace_worker_start_time_seconds{queue="io"} 1796508697.317127
# HELP trace_worker_last_poll_timestamp_seconds Unix time of this worker's last completed poll of its queue.
# TYPE trace_worker_last_poll_timestamp_seconds gauge
trace_worker_last_poll_timestamp_seconds{queue="io"} 1796508791.8670993
# HELP trace_worker_busy 1 while this worker runs a job, else 0.
# TYPE trace_worker_busy gauge
trace_worker_busy{queue="io"} 0
# HELP trace_worker_claims_total Jobs claimed by this worker.
# TYPE trace_worker_claims_total counter
trace_worker_claims_total{queue="io",kind="ai.intake"} 0
# HELP trace_worker_jobs_finished_total Job attempts finished by this worker, by outcome (retried = back to queued with backoff; lease_lost = fenced out after the lease expired).
# TYPE trace_worker_jobs_finished_total counter
trace_worker_jobs_finished_total{queue="io",kind="ai.intake",outcome="cancelled"} 0
trace_worker_jobs_finished_total{queue="io",kind="ai.intake",outcome="failed"} 0
trace_worker_jobs_finished_total{queue="io",kind="ai.intake",outcome="lease_lost"} 0
trace_worker_jobs_finished_total{queue="io",kind="ai.intake",outcome="retried"} 0
trace_worker_jobs_finished_total{queue="io",kind="ai.intake",outcome="succeeded"} 0
# HELP trace_worker_job_duration_seconds Wall time of one job attempt in this worker (claim to final write).
# TYPE trace_worker_job_duration_seconds histogram
trace_worker_job_duration_seconds_bucket{queue="io",kind="ai.intake",le="0.05"} 0
trace_worker_job_duration_seconds_bucket{queue="io",kind="ai.intake",le="0.1"} 0
trace_worker_job_duration_seconds_bucket{queue="io",kind="ai.intake",le="0.25"} 0
trace_worker_job_duration_seconds_bucket{queue="io",kind="ai.intake",le="0.5"} 0
trace_worker_job_duration_seconds_bucket{queue="io",kind="ai.intake",le="1.0"} 0
trace_worker_job_duration_seconds_bucket{queue="io",kind="ai.intake",le="2.5"} 0
trace_worker_job_duration_seconds_bucket{queue="io",kind="ai.intake",le="5.0"} 0
trace_worker_job_duration_seconds_bucket{queue="io",kind="ai.intake",le="10.0"} 0
trace_worker_job_duration_seconds_bucket{queue="io",kind="ai.intake",le="30.0"} 0
trace_worker_job_duration_seconds_bucket{queue="io",kind="ai.intake",le="60.0"} 0
trace_worker_job_duration_seconds_bucket{queue="io",kind="ai.intake",le="120.0"} 0
trace_worker_job_duration_seconds_bucket{queue="io",kind="ai.intake",le="300.0"} 0
trace_worker_job_duration_seconds_bucket{queue="io",kind="ai.intake",le="600.0"} 0
trace_worker_job_duration_seconds_bucket{queue="io",kind="ai.intake",le="+Inf"} 0
trace_worker_job_duration_seconds_sum{queue="io",kind="ai.intake"} 0.000000
trace_worker_job_duration_seconds_count{queue="io",kind="ai.intake"} 0
# HELP trace_worker_queue_wait_seconds Time a job was claimable before this worker claimed it (claim time - max(created_at, run_after)).
# TYPE trace_worker_queue_wait_seconds histogram
trace_worker_queue_wait_seconds_bucket{queue="io",kind="ai.intake",le="0.05"} 0
trace_worker_queue_wait_seconds_bucket{queue="io",kind="ai.intake",le="0.1"} 0
trace_worker_queue_wait_seconds_bucket{queue="io",kind="ai.intake",le="0.25"} 0
trace_worker_queue_wait_seconds_bucket{queue="io",kind="ai.intake",le="0.5"} 0
trace_worker_queue_wait_seconds_bucket{queue="io",kind="ai.intake",le="1.0"} 0
trace_worker_queue_wait_seconds_bucket{queue="io",kind="ai.intake",le="2.5"} 0
trace_worker_queue_wait_seconds_bucket{queue="io",kind="ai.intake",le="5.0"} 0
trace_worker_queue_wait_seconds_bucket{queue="io",kind="ai.intake",le="10.0"} 0
trace_worker_queue_wait_seconds_bucket{queue="io",kind="ai.intake",le="30.0"} 0
trace_worker_queue_wait_seconds_bucket{queue="io",kind="ai.intake",le="60.0"} 0
trace_worker_queue_wait_seconds_bucket{queue="io",kind="ai.intake",le="120.0"} 0
trace_worker_queue_wait_seconds_bucket{queue="io",kind="ai.intake",le="300.0"} 0
trace_worker_queue_wait_seconds_bucket{queue="io",kind="ai.intake",le="600.0"} 0
trace_worker_queue_wait_seconds_bucket{queue="io",kind="ai.intake",le="+Inf"} 0
trace_worker_queue_wait_seconds_sum{queue="io",kind="ai.intake"} 0.000000
trace_worker_queue_wait_seconds_count{queue="io",kind="ai.intake"} 0
# HELP trace_worker_heartbeats_total Lease renewals attempted by this worker, by result.
# TYPE trace_worker_heartbeats_total counter
trace_worker_heartbeats_total{queue="io",result="error"} 0
trace_worker_heartbeats_total{queue="io",result="lease_lost"} 0
trace_worker_heartbeats_total{queue="io",result="ok"} 0
# HELP trace_worker_expired_leases_recovered_total Expired leases this worker's reaper re-queued, cancelled or failed.
# TYPE trace_worker_expired_leases_recovered_total counter
trace_worker_expired_leases_recovered_total{queue="io"} 0
# HELP trace_worker_db_errors_total Polls that failed because the database was unavailable.
# TYPE trace_worker_db_errors_total counter
trace_worker_db_errors_total{queue="io"} 0
# HELP trace_analysis_recover_seconds analysis.recover handler time (engine evaluations, search and ranking; excludes the final database write), by result.
# TYPE trace_analysis_recover_seconds histogram
# HELP trace_analysis_engine_evaluations_total Deterministic engine evaluations spent by analysis.recover in this worker.
# TYPE trace_analysis_engine_evaluations_total counter
# HELP trace_db_pool_connections Connections of this process's database pool.
# TYPE trace_db_pool_connections gauge
trace_db_pool_connections{state="checked_out"} 0
trace_db_pool_connections{state="idle"} 1
trace_db_pool_connections{state="size"} 2
```
