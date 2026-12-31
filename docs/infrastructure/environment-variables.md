# Environment variables

Source of truth: `backend/app/config.py` (Settings), `backend/app/jobs/worker.py` (worker flags),
`backend/migrations/env.py`, `Dockerfile`. Template: `.env.example`. Never commit real values.
Secrets go into the provider's secret settings (Render → Environment, GitHub → Environments →
secrets), never into issues, PRs, chat or documents.

| Variable | Purpose | Secret | Public demo (Render `trace-demo`) | V2 staging API+workers | Migrations (GitHub `staging`) | Local |
|---|---|---|---|---|---|---|
| `PORT` | listen port (Render sets it) | no | set by Render | set by Render | — | 8000 |
| `TRACE_ENV` | `development` / `test` / `production`; production refuses the dev identity | no | **production** | **production** | — | development |
| `TRACE_LLM_ENABLED` | allow Gemini (needs key + model too) | no | **false** | false unless the team decides | — | false |
| `GEMINI_API_KEY` | Gemini key, backend only | **yes** | unset | unset | — | optional |
| `GEMINI_MODEL` | model id | no | unset | unset | — | optional |
| `TRACE_MAX_LLM_CALLS` | per-run LLM calls (0–10) | no | default 4 | 4 | — | 4 |
| `TRACE_DAILY_LLM_CALL_LIMIT` | daily cap; 0 = none allowed. V2: enforced globally in PostgreSQL (`trace_llm_take`, migration 0009, D-84) | no | default 0 | 0 | — | 0 |
| `TRACE_ORG_CREATOR_APPROVAL_LIMIT_MINOR` | approval limit of the member who creates an organization, minor units (issue #40, option b, D-85). **Unset = default deny**: the creator cannot approve and cannot delegate approval | no | — | team decision (unset until decided) | — | unset (the local journey passes 500000 on the command line) |
| `TRACE_ORG_CREATOR_APPROVAL_CURRENCY` | currency of that limit | no | — | EUR | — | EUR |
| `TRACE_LLM_TIMEOUT_SECONDS` | per call | no | default 30 | 30 | — | 30 |
| `TRACE_MAX_SIMULATIONS` | v1 search budget | no | default 100 | — | — | 100 |
| `TRACE_DB_PATH` | v1 SQLite (sessions, runs) | no | default (ephemeral) | default | — | ./data/… |
| `TRACE_STATIC_DIR` | SPA directory | no | auto | auto | — | auto |
| `TRACE_SINGLE_INSTANCE`, `TRACE_RUN_STALE_AFTER_S`, `TRACE_SESSION_TTL_HOURS`, `TRACE_MAX_SESSIONS`, `TRACE_SESSION_CREATE_PER_MINUTE` | v1 demo hardening | no | defaults | defaults | — | defaults |
| `TRACE_BENCH_DIR` | benchmark reports served by `/api/benchmarks/latest` | no | default | default | — | default |
| `TRACE_METRICS_ENABLED` | expose `/metrics` | no | false | optional | — | false |
| `TRACE_FEATURE_API_V2` | mount `/api/v2` (needs a database URL) | no | **false** | true | — | as needed |
| `TRACE_DATABASE_URL` | app role URL (NOBYPASSRLS) | **yes** | **unset** | `trace_app` @ Neon, direct, `sslmode=require` | `TRACE_STAGING_DATABASE_URL` (preflight) | compose |
| `TRACE_MIGRATION_DATABASE_URL` | migration role (BYPASSRLS, owner) | **yes** | unset | **never** | `TRACE_STAGING_MIGRATION_DATABASE_URL` | compose |
| `TRACE_DEV_AUTH` | test-only cookie identity | no | **false** | **false** (refused in production) | — | true for local smoke only |
| `TRACE_JOB_MAX_ACTIVE_PER_TENANT` | job admission cap | no | — | 50 | — | 50 |
| `TRACE_ANALYSIS_MAX_SIMULATIONS` | evaluations per analysis (10–1000) | no | — | 100 | — | 100 |
| `TRACE_SSE_POLL_S`, `TRACE_SSE_HEARTBEAT_S`, `TRACE_SSE_MAX_DURATION_S`, `TRACE_SSE_MAX_STREAMS`, `TRACE_SSE_MAX_STREAMS_PER_TENANT` | SSE polling and limits | no | — | defaults (0.5 s, 15 s, 300 s, 200, 20) | — | defaults |
| `TRACE_JOB_LEASE_S`, `TRACE_JOB_TENANT_CAP` | worker lease and per-tenant running cap | no | — | 30, 4 | — | 30, 4 |
| `POSTGRES_PASSWORD`, `TRACE_APP_PASSWORD`, `TRACE_MIGRATOR_PASSWORD`, `TRACE_PG_PORT` | local compose only | local secrets | — | — | — | compose |
| OIDC issuer / client id / client secret | TEN-02 (Aya 1 defines the names) | client secret **yes** | — | after TEN-02 | — | — |

**GitHub secrets used by `staging-db.yml`:** `TRACE_STAGING_DATABASE_URL` and
`TRACE_STAGING_MIGRATION_DATABASE_URL`, in the `staging` environment. They are mapped to the
variable names above at run time and never printed.
