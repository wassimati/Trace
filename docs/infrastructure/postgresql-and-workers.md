# Managed PostgreSQL and workers (Track B)

## What the job platform needs from PostgreSQL

| Mechanism | Where | Requirement on the provider |
|---|---|---|
| Tenant context `set_config('app.tenant_id', …, true)` | `app/platform/db.py` `tenant_tx` | the whole transaction on one server connection (direct, session pooler, or a transaction pooler) |
| Row-Level Security, `ENABLE` + `FORCE` | migrations 0001–0004 | the app role must be NOBYPASSRLS, not superuser and not the owner |
| Job claim `FOR UPDATE SKIP LOCKED`, lease, fencing token | `trace_claim_job()` (SECURITY DEFINER) | the function owner, the migration role, needs BYPASSRLS (claims cross tenants) |
| Operational lock `pg_advisory_xact_lock[_shared]` | `lock_operational_state` | transaction-scoped advisory locks (all poolers allow them; session-level ones are not used) |
| SSE | short polling, one query per 0.5 s per open stream | no LISTEN/NOTIFY needed |
| Prepared statements | psycopg 3 prepares a query after 5 executions | direct, session mode, or a pooler that supports protocol prepared statements (Neon yes; Supabase 6543 no) |

PgBouncer's feature table lists only session-level features as unsupported in transaction mode
(https://www.pgbouncer.org/features.html), and TRACE uses none of them. So a transaction pooler
is compatible **as long as** every tenant query runs inside `tenant_tx` (an explicit
transaction), which the code and the RLS tests already require. This is an inference from the
documentation; the preflight checks it live on the target.

## Primary: Neon Free (Frankfurt, PostgreSQL 16)

1. Create the project (human guide step 3). The console role (for example `neondb_owner`) is in
   `neon_superuser` and has BYPASSRLS. It becomes the **migration role**.
2. Create the app role **with SQL** (roles created in the console would join `neon_superuser`
   and get BYPASSRLS):
   ```sql
   CREATE ROLE trace_app LOGIN NOBYPASSRLS NOSUPERUSER NOCREATEDB NOCREATEROLE PASSWORD '…';
   ```
   Run it in Neon's SQL editor as the owner role, with a password generated there. Do not paste it
   anywhere else.
3. `TRACE_STAGING_MIGRATION_DATABASE_URL` = owner role, **direct** host, `sslmode=require`.
   `TRACE_STAGING_DATABASE_URL` = `trace_app`, direct host, `sslmode=require`. Both go into GitHub
   → Settings → Environments → `staging` → secrets. Only the second also goes into the Render
   staging service.
4. Actions → "Staging database (manual)" → Run with `migrate = false`: the preflight must pass
   (owner role BYPASSRLS, app role clean). Then run with `migrate = true`.
5. Neon settings: autoscaling max **0.25 CU**; keep scale-to-zero (it cannot be disabled on Free).

**Budget.** 100 CU-h per month = 400 awake hours at 0.25 CU. The workers keep the database
awake only while the Render container is awake (it sleeps after 15 idle minutes), so 400 hours
covers normal staging use. A worker hosted elsewhere and polling around the clock would use
about 186 CU-h and suspend the database mid-month.

## Fallback: Supabase Free

* Free projects pause after a week of inactivity, have 500 MB and no backups.
* Direct connections are IPv6-only, and Render's IPv6 egress is *unverified*. Use the **shared
  pooler in session mode (port 5432)**, which is IPv4 and supports prepared statements.
* Never use port 6543 (transaction mode without prepared statements); the preflight refuses it.
* Roles: create `trace_app` with SQL as above. Supabase's `postgres` role is the migration role
  **only if the preflight confirms it has BYPASSRLS**. Otherwise the job-claim functions cannot
  see other tenants' jobs and Supabase is not usable as is.

## Third option: Aiven Free

There is no pooler and a maximum of 20 connections. TRACE uses 9 (`max_overflow=0` everywhere).
Aiven may move the service to another region at any time, so latency is unpredictable.

## Preflight: `scripts/check_postgres_target.py`

* **Run it:** locally with the two URLs in your shell, or through the manual workflow
  `.github/workflows/staging-db.yml`.
* **Checks:**
  - PG >= 16;
  - TLS on non-local hosts;
  - `set_config(…, true)` is scoped to its transaction;
  - xact advisory lock and SKIP LOCKED work;
  - app role is not superuser, is NOBYPASSRLS, has no membership in a bypassing role, and owns no table;
  - the migration role has BYPASSRLS or is superuser;
  - the Supabase transaction port is refused.
- **Output:** never prints a URL, user password or exception message (only the exception type and host).
- **Tests:** `backend/tests/platform/test_postgres_preflight.py` (6 tests: the correct split passes;
  owner-as-app, membership in a bypassing role, port 6543 and a missing URL fail; no secret in the
  output). Rehearsed locally on PostgreSQL 16 before and after `alembic upgrade head`.

## Workers

| Option | Cost | Card | Always on | Guarantees | Use when |
|---|---|---|---|---|---|
| **In the staging API container** (selected) | $0 | no | while the service is awake | full (lease, fencing, retries) | staging, demo scale |
| Railway Free | $0 until $5 of usage | no | yes, until the credit runs out | full | a worker must run without traffic |
| Oracle A1 VM | $0 | verification | yes, but reclaimed if idle 7 days | full | longer-lived staging; you patch the VM |
| Render Background Worker | $7/mo (pricing page) | yes | yes | full | after a paid decision |
| Cloud Run worker pool | ≈ $11.61/mo for 1 vCPU all month | billing account | yes | full | GCP adoption |
| Local worker | $0 | — | while a laptop runs | full | supervised demo only |

Every option runs the same command:
`python -m app.jobs.worker --queue cpu` (or `io`), with `TRACE_DATABASE_URL` and `TRACE_ENV`.
SIGTERM finishes the current job (compose gives 60 s); a killed job is recovered after its
lease (default 30 s, `TRACE_JOB_LEASE_S`).

**Not done yet, on purpose: the staging image.** The root `Dockerfile` (public demo) does not
install the `platform` dependency group, and `ops/platform.Dockerfile` (workers and migrations)
does not build the SPA. The staging service needs both and a start command that runs uvicorn plus
the two workers and forwards SIGTERM. I did not add it, because:

1. a staging service cannot be exposed until production login exists (TEN-02);
2. the root Dockerfile feeds the public demo, and changing it now risks the submission.

The plan (WP "staging image", after the hackathon): add a `TRACE_UV_GROUPS` build argument to the
root Dockerfile (default empty = today's image byte for byte), copy `migrations/`, and add
`ops/staging/start.sh` (uvicorn in the foreground; workers as children; `trap` forwards TERM).
Verify locally with the compose PostgreSQL, then on Neon.
