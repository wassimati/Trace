# ADR 0011 — Release, deployment and observability baseline

- Status: Accepted (hosting provider still to be confirmed by the team)
- Date: 2026-12-05
- Related: [../deployment.md](../deployment.md)

## Context

TRACE ships as one Docker image that serves the API and the built SPA on the same origin.
CI on GitHub Actions runs ruff, pytest, eslint, tsc, vitest, the frontend build and a
contracts drift check. Four contributors work in parallel on team branches. A stable demo
must stay reachable without cost, and the platform track adds PostgreSQL and worker
processes that ordinary demo development must not require.

## Decision

### Branches and releases

1. `main` holds **verified releases only**. `develop` is the integration branch.
2. All changes arrive by pull request with green CI; **no force push** to shared branches,
   no history rewrite on `main`.
3. A release is tagged on `main` after CI, the smoke check and a demo walkthrough pass.

### Local development

4. **Docker Compose** for reproducible local development. The default services run the demo
   (API plus SPA, SQLite). Opt-in profiles:
   - `platform`: PostgreSQL, a one-shot `migrate` service (Alembic as `trace_migrator`)
     and a worker;
   - `observability`: Prometheus and Grafana.
5. `make` targets stay the entry points; nothing in the platform or observability profiles
   is needed to run tests in deterministic mode.

### CI/CD

6. **GitHub Actions** remains the CI system. Jobs: lint, type check, tests, contracts drift,
   build. Platform tests that need PostgreSQL run against a service container. Tests never
   need an LLM key.

### Observability

7. A Prometheus endpoint `/metrics` is **opt-in** through `TRACE_METRICS_ENABLED`. Off by
   default; when on, it exposes no tenant data or free text. PLT-06 (in review) adds:
   - an optional bearer token, `TRACE_METRICS_TOKEN` (constant-time compare, never logged),
     required whenever a metrics port is reachable outside a private network;
   - **one target per process**: each worker process serves its own counters on
     `TRACE_WORKER_METRICS_PORT` (off when unset); the API's `/metrics` never claims to
     contain worker counters;
   - queue state (jobs by queue and status, oldest queued age) read from PostgreSQL at
     scrape time through a SECURITY DEFINER aggregate, so it is correct for any number of
     processes and needs no cross-tenant access by the app role.
   Inventory, targets, PromQL and a real sample: [METRICS.md](../observability/METRICS.md).
8. **OpenTelemetry tracing is optional and OFF by default** (PLT-06, in review): it needs
   `TRACE_OTEL_ENABLED=true` *and* the optional `otel` dependency group, which neither the
   demo image nor the platform image installs by default (`ops/platform.Dockerfile`
   `--build-arg TRACE_OTEL=true`). Spans: one per API request (route template, method,
   status) and one per job attempt in a worker (kind, queue, attempt, outcome); attributes
   are allowlisted, exceptions are recorded by type only, and no tenant id, payload or free
   text is exported. API and worker spans of the same job are not linked yet (no trace
   context column on `jobs`); logs correlate them by job id.
9. Logs are structured; incident free text, tokens and credentials are never logged.

### Stable demo hosting

10. The stable demo may be deployed **only to approved free infrastructure**. Render's free
    tier is the primary candidate. It sleeps when idle and has no persistent disk, so the
    demo **seeds its synthetic world on start** and treats all demo state as disposable.
11. No production tenant data is ever hosted on the demo instance.
12. No deployment link is published until a deployment actually exists and passes the smoke
    check.

## Consequences

- The demo remains a single container with no external dependencies.
- The platform profile gives every contributor the same PostgreSQL and worker setup.
- Cold starts after sleep are visible to demo users; warm-up before presentations is a
  manual step.
- A paid host, managed PostgreSQL or a production environment for tenants requires a new
  team decision.

## Alternatives rejected

| Alternative | Why rejected | Adoption trigger |
|---|---|---|
| Jenkins | Extra server to run; GitHub Actions already covers CI | A requirement GitHub Actions cannot meet (for example an air-gapped customer build) |
| Kubernetes | Compose and a PaaS cover dev, demo and pilot | Several independently scaled services with an operator available |
| Trunk-only (no `develop`) | Four parallel streams need an integration point before release | Integration becomes routine and CI includes end-to-end checks |
| Paid hosting for the demo | No approved budget | Team decision with budget |
| Mandatory observability stack | Slows ordinary development | — (kept as opt-in profile) |

## Revisit criteria

- The free host changes its terms or becomes unsuitable for the demo.
- A pilot tenant needs a production environment (then: EU region, managed PostgreSQL with
  point-in-time recovery, secrets store, staging with manual promotion).
- OpenTelemetry spans must be linked from API to worker (needs a trace context stored with
  the job), or a collector/backend is chosen for a shared environment.
