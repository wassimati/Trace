# V2 staging image: one image, four process modes

Owner: Wassim. Status: **[implemented]** (in the repository, tested locally with a throwaway
PostgreSQL, **not deployed**). Measured **2026-12-05**. A staging service still cannot be exposed
before production login exists (TEN-02): with `TRACE_ENV=production` the v2 endpoints have no
identity provider, and the test-only `TRACE_DEV_AUTH` is refused.

## What changed and what did not

* The root `Dockerfile` takes a build argument `TRACE_UV_GROUPS` (default empty).
  * **Empty (default): the public demo image.** Same packages, same files, same `CMD`, `ENV`,
    user and port as before (evidence below). Render's `trace-demo` service builds this.
  * **`platform`:** additionally installs the `platform` dependency group (SQLAlchemy, psycopg,
    Alembic), copies `backend/migrations/`, `backend/alembic.ini` and `ops/staging/`. The
    default `CMD` is unchanged (the API, as in the demo); the modes need the command
    `sh /app/ops/staging/start.sh`.
* `ops/staging/start.sh` (POSIX sh) chooses the mode from `TRACE_PROCESS_MODE`.
* `ops/staging/supervise.py` (standard library only) supervises several processes in one
  container. Python rather than sh: POSIX sh has no `wait -n`, and `kill -0` cannot tell a dead,
  unreaped child from a live one, so a shell loop would miss a crashed worker or poll `/proc`.
* `GET /api/health/ready` (new, `include_in_schema=False`, so `openapi.json` is unchanged) checks
  that the app role reaches PostgreSQL and the migrated schema. `GET /api/health` is unchanged.
* `ops/platform.Dockerfile` and `compose.yaml` are **unchanged**; compose keeps using them for
  `migrate`, `worker-cpu` and `worker-io`. The staging image could replace `platform.Dockerfile`
  (same dependency group, same commands via `TRACE_PROCESS_MODE=worker|migrate`), but it also
  builds the SPA (about 1 min more per build), so local compose keeps the lighter image.

## Modes

| `TRACE_PROCESS_MODE` | Runs | PID 1 | Needs |
|---|---|---|---|
| `api` (default) | `uvicorn app.main:app --host 0.0.0.0 --port $PORT --workers 1 --proxy-headers`, the demo command | uvicorn (`exec`) | nothing (v2 needs `TRACE_DATABASE_URL`) |
| `worker` | `python -m app.jobs.worker --queue Q` for each Q in `TRACE_WORKER_QUEUES` | the worker if one queue, else the supervisor | `TRACE_DATABASE_URL` |
| `combined` | the API, then one worker per entry of `TRACE_WORKER_QUEUES` | the supervisor | `TRACE_DATABASE_URL` |
| `migrate` | `alembic upgrade head` as the **migration** role, then exits | alembic (`exec`) | `TRACE_MIGRATION_DATABASE_URL` |

* **Migrations never run on start.** Several replicas starting together must not race on the
  schema, and the app role cannot migrate (not the owner). Run `migrate` once per release,
  before the rollout. Without `TRACE_MIGRATION_DATABASE_URL` it refuses (exit 2).
* **Refusals (exit 2, before anything starts):** unknown mode; unknown queue; empty queue list;
  `worker`/`combined` without `TRACE_DATABASE_URL`; `TRACE_DEV_AUTH` true while `TRACE_ENV` is
  `production` or unset (the image sets `TRACE_ENV=production`). The API's own settings
  validation refuses the same combination.
* **Combined start is staggered:** uvicorn starts alone; the workers start once the API listens
  (bounded by `TRACE_START_TIMEOUT_S`, else the container fails). At 0.1 CPU this made the API
  answer 2.5 times sooner with the workers ready at the same time (table below).
* **Fail fast:** if any child exits while no stop was requested (any code, even 0), the
  supervisor stops the others and exits 1, so the platform restarts the whole container. An API
  without workers (jobs queued forever) is never left running.
* **Stop:** SIGTERM/SIGINT are forwarded as SIGTERM to every child. uvicorn drains requests; a
  worker finishes its current job, then exits. After `TRACE_STOP_GRACE_S` the rest get SIGKILL;
  the killed job keeps its lease, which expires (`TRACE_JOB_LEASE_S`, 30 s), and any worker's
  reaper retries it (attempt + 1) or fails it after `max_attempts`. A second signal kills at
  once. Exit 0 if every child stopped cleanly (exit 0, or death by the forwarded SIGTERM, which
  uvicorn re-raises after its graceful shutdown), else 1. **Set the platform's stop timeout
  above `TRACE_STOP_GRACE_S`** (`docker stop -t 60`; on Render, check the service's shutdown
  delay setting), otherwise the platform's SIGKILL comes first; the lease still recovers jobs.

## Environment variables

Only names; values for a real environment are secrets kept in the platform, never in the repo.

| Variable | Modes | Default | Notes |
|---|---|---|---|
| `TRACE_PROCESS_MODE` | all | `api` | `api`, `worker`, `combined`, `migrate` |
| `TRACE_WORKER_QUEUES` | worker, combined | `cpu io` | space-separated; repeat a queue for more processes (`cpu cpu io`). Today only `ai.intake` (not implemented) uses `io`: `cpu` alone saves about 60 MiB and its polling, but an `io` job would then wait |
| `TRACE_STOP_GRACE_S` | worker (several), combined | `50` | SIGTERM → SIGKILL delay, (0, 3600] |
| `TRACE_START_TIMEOUT_S` | combined | `300` | the API must listen within this, else exit 1 |
| `TRACE_JOB_LEASE_S` | worker, combined | `30` | read by the worker |
| `PORT` | api, combined | `8000` | Render sets it |
| `TRACE_ENV` | all | `production` (image) | never `development` on a reachable service |
| `TRACE_FEATURE_API_V2` | api, combined | `false` | `true` for staging |
| `TRACE_DATABASE_URL` | api, worker, combined | none | **secret**, app role (`trace_app`, NOBYPASSRLS) |
| `TRACE_MIGRATION_DATABASE_URL` | migrate only | none | **secret**, migration role; never give it to api/worker/combined |
| `TRACE_DEV_AUTH` | — | `false` | must stay unset/false: refused in production |

## Commands

```bash
# demo image (unchanged) and staging image
docker build -t trace:demo .
docker build --build-arg TRACE_UV_GROUPS=platform -t trace:staging .

# one-off, per release, before the rollout
docker run --rm -e TRACE_PROCESS_MODE=migrate -e TRACE_MIGRATION_DATABASE_URL=... \
  trace:staging sh /app/ops/staging/start.sh

# all-in-one (staging), or the pieces separately
docker run -d -p 8000:8000 --stop-timeout 60 -e TRACE_PROCESS_MODE=combined \
  -e TRACE_FEATURE_API_V2=true -e TRACE_DATABASE_URL=... trace:staging sh /app/ops/staging/start.sh
docker run -d -e TRACE_PROCESS_MODE=worker -e TRACE_WORKER_QUEUES=cpu \
  -e TRACE_DATABASE_URL=... trace:staging sh /app/ops/staging/start.sh

curl -s localhost:8000/api/health/ready   # 200 {"status":"ready","database":"ok"} or 503 NOT_READY
```

`/api/health/ready` opens a fresh connection per call (no pool, 3 s connect and statement
timeouts), so a silently dropped connection cannot hang it, and answers 503 without driver text.
Without API v2 or `TRACE_DATABASE_URL` it answers 200 `database: not_configured` (the demo).

## Render configuration for a future staging service [proposed, not created]

A second web service; `trace-demo` is not touched. Settings by name only:

* Runtime Docker, Dockerfile `./Dockerfile`, context `.`, branch `develop` (or a release tag).
* Build argument `TRACE_UV_GROUPS=platform`. Render documents that a Docker service's
  environment variables are available to the build as build arguments; verify in the Render
  docs/dashboard when the service is created, and check the build log for the
  `--group platform` sync.
* Docker command: `sh /app/ops/staging/start.sh`. Health check path: `/api/health/ready`
  (a failing database then marks the service unhealthy; use `/api/health` if restarts on database
  blips are not wanted).
* Environment: `TRACE_PROCESS_MODE=combined`, `TRACE_ENV=production`, `TRACE_FEATURE_API_V2=true`,
  `TRACE_DATABASE_URL` (secret, app role), optionally `TRACE_WORKER_QUEUES`, `TRACE_STOP_GRACE_S`,
  `TRACE_METRICS_ENABLED`. **Not** `TRACE_MIGRATION_DATABASE_URL`, **not** `TRACE_DEV_AUTH`.
* Migrations: run the `migrate` command above once per release from a trusted machine (or a
  platform one-off job/pre-deploy command if the plan offers one), never from the service.
* Connection pooling mode of the managed database (e.g. Neon's pooled endpoint) is **not tested**
  here; the tests used a direct PostgreSQL 16 connection.

## Evidence: the default image is unchanged

`trace-default-before` was built from a `git archive` of 24ed2d5 (base commit) in a scratch
directory, `trace-default-after` from this branch, both with plain `docker build .`.

| Check | Result |
|---|---|
| `docker inspect` Config: `Cmd`, `Entrypoint`, `Env`, `WorkingDir`, `User`, `ExposedPorts`, `Volumes`, `Labels`, `StopSignal`, `Healthcheck` | identical |
| Installed distributions (`importlib.metadata`, 41) | identical |
| File list of the whole file system (15,889 entries: path, type, size, mode, owner) | identical except `app/api/routes_health.py` (the readiness route) |
| Content (sha256) of 10,836 non-bytecode files | identical except `routes_health.py` and nondeterministic files: `/etc/hostname`, `/etc/hosts` (per container) and 41 uv HTTP-cache metadata files (`/root/.cache/uv/wheels-v6/**/*.http`, fetch timestamps) |
| Bytecode (2,324 `.pyc`, content after the 16-byte header) | identical |
| `GET /api/health` body, `GET /openapi.json` (sha256), SPA `/` | identical / identical / 200 both |
| Layers | 23 → 24 history entries: the `ARG` line (0 B); every layer size identical |
| No staging files in the demo image | `/app/ops`, `/app/backend/migrations`, `alembic.ini`, `/tmp/staging` absent |

Staging image: +6 distributions exactly (`alembic`, `Mako`, `MarkupSafe`, `psycopg`,
`psycopg-binary`, `SQLAlchemy`), 615 MB vs 513 MB.

## Measurements (combined mode at Render-Free-like limits)

**Setup.** 2026-12-05; Intel Core i7-7920HQ @ 3.10 GHz (MacBook Pro, macOS 13); Docker Desktop,
engine 28.5.1, VM with 8 CPUs and 7.66 GiB. Every TRACE container ran with `--memory 512m
--cpus 0.1`, `TRACE_ENV=production`, `TRACE_FEATURE_API_V2=true`, the app role, against
`postgres:16-alpine` in another local container on the same Docker network (roles from
`ops/postgres/roles.sql`, schema from the image's `migrate` mode). **The host was shared with
other workloads:** the 1-minute load average varied between 7 and 87, so CPU-bound timings below
vary by up to about 3 times; the load is given where it was recorded (n/r = not recorded, taken
during the busy period). Memory figures are not affected.

**How jobs were submitted (honest path).** Production login does not exist and `TRACE_DEV_AUTH`
is refused in production, so no job was submitted over HTTP. A host-side script used the
platform layer directly, as `scripts/bench_analyses.py` does: migration role → organization;
app role → network records, snapshot compile + activation, incident, then N
`AnalysisStore.create` calls (search budget 100). Only the **workers inside the container**
executed the jobs. Run time = `finished_at − started_at`, queue wait = `started_at −
created_at` from the `jobs` table. Memory: per-process `VmRSS`/`VmHWM` (peak) from `/proc`, the
container's cgroup `memory.current`/`memory.peak`. CPU: cgroup `cpu.stat usage_usec`.

### Start-up (`docker run` → `/api/health/ready` 200, → last `worker.started` log line)

| Mode | Load | API ready | Workers ready | Container CPU used |
|---|---|---|---|---|
| `api` | 8 to n/r | 42.9, 45.7, 47.7, 48.4 s | — | — |
| `worker`, `cpu` (exec'd) | n/r | — | 32.5 s | — |
| `worker`, `cpu io` (supervised) | n/r | — | 88.3 s | — |
| `combined`, all three at once (no stagger) | ~10 | 97.5 s | 88.6 s | 10.5 s |
| `combined`, all three at once (first image) | n/r | 104.6 s | — | — |
| **`combined`, staggered (final)** | ~10 | **38.9 s** | **90.2 s** | 9.0 s |
| `combined`, staggered | ~30 | 76.3 s | 171.2 s | — |
| `combined`, staggered | ~70 | 112.6 s | 260.1 s | 27.8 s (incl. 1 min idle) |

For comparison, the v1 demo on Render Free cold-started in 17.5 s (current-state.md), against
43–48 s for the same API here at `--cpus 0.1`: these local numbers are a pessimistic bound.

### Idle memory

| Mode | Per process (VmRSS) | Container (cgroup) |
|---|---|---|
| `combined` | supervisor 14–17 MB, API 102 MB, worker cpu 79 MB, worker io 79 MB | 199–208 MiB |
| `api` | API 102 MB | 79–82 MiB |
| `worker`, `cpu` | worker 79 MB | 58 MiB |
| `worker`, `cpu io` | supervisor 14 MB, 2 × 79 MB | 122 MiB |

RSS includes shared library pages in every process, hence the sums exceed the cgroup figure.
Idle CPU of `combined`: 0.63 CPU-s per minute (about 10 % of the 0.1-CPU quota: workers poll
every second). The v1 smoke (`scripts/smoke.py --spa`) passes against `combined` in production
mode; API RSS afterwards 110 MB.

### Real analyses (combined, final image; earlier image run in brackets)

| Snapshot | Jobs | Run time min / median / max | Queue wait median / max | Container CPU | cpu worker peak RSS | Container peak |
|---|---|---|---|---|---|---|
| `demo_mini` (5 vehicles) | 10 at once | 3.3 / 4.1 / 8.9 s [4.1 / 4.8 / 5.1] | 25.8 / 44.6 s [22.3 / 44.7] | 5.1 s | 85 MB | 210 MiB [206] |
| `generated_s7_v50` (50) | 3 at once | 23.3 / 25.4 / 38.1 s [29.8 / 30.6 / 45.4] | 26.4 / 49.9 s [31.0 / 76.7] | 8.8 s | 130 MB | 254 MiB [249] |
| `generate(7, 250)` (250) | 1 | 162.6 s [176.5] | 0.6 s | 16.6 s | 326 MB [325] | **446 MiB** [439] |

Across the whole session the database held 42 analysis jobs: 40 succeeded at attempt 1, the 2
deliberately interrupted ones (failure tests) at attempt 2; none failed. No OOM kill (`memory.events oom_kill 0`). After the
250-vehicle job the cpu worker kept 232–238 MB RSS (CPython does not return the memory), so the
container stayed at 348–368 MiB.

### Failure modes

| Test | Result |
|---|---|
| `migrate` without `TRACE_MIGRATION_DATABASE_URL` | refused, exit 2 |
| `migrate` on an empty database, then again | head `0004_decisions`, exit 0; second run no-op, exit 0 |
| `docker stop -t 70`, idle | 8.5 s (the worker processes need about 7 s to exit at 0.1 CPU). This run exited 1 because uvicorn re-raises SIGTERM (exit 143); fixed, see next row |
| `docker stop -t 70`, demo analysis in flight | job finished during shutdown (17.9 s instead of about 4 s: shutdown work shares the CPU), every child exited cleanly, **exit 0**, 40.1 s |
| `docker stop -t 70`, 50-vehicle analysis in flight (about 60 % done) | grace of 50 s expired → workers SIGKILLed, exit 1, 55.0 s. Job stayed `running`; its lease expired and another worker's reaper logged `RETRY_SCHEDULED lease expired (worker lost)`; attempt 2 succeeded after the restart |
| `kill -9` of the cpu worker during a 50-vehicle analysis | supervisor `unexpected_exit` (137), others stopped, **container exit 1** 7.4 s later. After `docker start`: API listening at 57 s, workers at about 2 min, the reaper requeued the job at once (lease long expired), attempt 2 succeeded 151.4 s after the restart |
| `kill -9` of the API | container exit 1, 7.9 s later; both workers stopped cleanly (exit 0) |
| Database unreachable (network disconnected) | `/api/health/ready` 503 `NOT_READY` in 0.2 s, no driver text; `/api/health` still 200; 200 again after reconnect. A first version with a pooled connection hung for minutes on the dead connection; it now uses a fresh connection with timeouts |

## Verdict: does `combined` fit 512 MB / 0.1 CPU?

* **Correctness: yes.** Fail-fast, signal forwarding, bounded shutdown and lease recovery
  behaved as designed in every test above.
* **Memory: yes for demo and 50-vehicle networks** (peak 210–254 MiB, more than 250 MiB
  headroom). **Not reliably for 250 vehicles:** one analysis peaked at 446 MiB (87 %), leaving
  66 MiB, and the worker keeps about 235 MB afterwards. Only one 250-vehicle analysis per
  container start was measured; several in a row, concurrent v1 demo traffic or larger networks
  were not tested and could reach the limit.
* **CPU: this is the real limit.** At 0.1 CPU the API answers 39–113 s after a start (cold
  start after every Render Free sleep), the workers 90–260 s; a demo analysis takes 3–9 s, a
  50-vehicle one 23–45 s, a 250-vehicle one about 3 minutes; ten demo analyses queue for up to
  45 s. A 50-vehicle job in flight does not finish inside a 50 s grace period (the lease recovers
  it).

**Recommendation.** Use `combined` on Render Free only for a private staging service with
demo-sized networks (≤ 50 vehicles), expecting slow cold starts. For 250-vehicle networks or
usable latency, use an instance with at least 0.5 CPU and 1 GB, or move the cpu worker out
(`TRACE_PROCESS_MODE=worker`, same image), which are the move-out triggers of architecture.md §4.
With no `io` job implemented yet, `TRACE_WORKER_QUEUES=cpu` saves about 60 MiB and some CPU.

## Tests and CI

* `backend/tests/ops/test_staging_start.py`: start.sh refusals; supervisor fail fast (non-zero
  and zero exits), SIGTERM forwarding, clean stop on forwarded SIGTERM, grace-period SIGKILL,
  staggered start and failure before the port opens. Runs real processes, no Docker.
* `backend/tests/api/test_health.py`: `/api/health/ready` without a database, with an
  unreachable one (503, no URL or password in the body) and absent from the OpenAPI document.
* CI job `staging-image` builds the `platform` variant in parallel with the other jobs and checks
  the packages, the copied files and three start.sh refusals. It does not start PostgreSQL.
