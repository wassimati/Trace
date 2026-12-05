# Human setup guide (account steps only a person can do)

Ordered by dependency. **Mandatory now: nothing.** The public demo is already deployed and
verified. Steps 1–2 make the demo safer for judging. Steps 3–6 are for V2 staging and should
wait until production login (TEN-02) exists and the hackathon judging is over. Nothing here
requires a payment card or a paid plan; stop if a page asks for one.

## Before judging (Track A)

### 1. Render: confirm the deployed commit and turn off auto-deploy (2 min)
1. https://dashboard.render.com → service **trace-demo** → **Events**: the latest deploy should name
   commit `800cf6a` ("Merge pull request #4"). The frontend files served today are byte-identical
   to a local build of that commit (current-state.md), but only the dashboard shows the backend
   commit.
2. **Settings → Build & Deploy → Auto-Deploy: "No"** (or "After CI checks pass" at minimum).
   Otherwise every merge into `main` redeploys the judged demo without a check.
3. Optional: **Settings → Health Check Path** = `/api/health`.

### 2. Before a judging session or recording
Open https://trace-demo-mf8k.onrender.com/api/health and wait for `{"status":"ok"…}`. A sleeping
Free service needs about a minute to wake. Do not set up an automated pinger: it would keep
the service awake artificially and spend the workspace's 750 hours.

## V2 staging (Track B), after TEN-02 and after judging

### 3. Neon: staging database (mandatory for Track B)
1. https://console.neon.tech → sign up with GitHub (no card).
2. Create project: name `trace-staging`, PostgreSQL **16**, region **AWS Europe Central 1
   (Frankfurt)**. Plan: **Free**.
3. Project settings → Compute: autoscaling **min 0.25, max 0.25 CU**. Leave scale-to-zero on.
4. SQL Editor (as the default owner role) → run
   `CREATE ROLE trace_app LOGIN NOBYPASSRLS NOSUPERUSER NOCREATEDB NOCREATEROLE PASSWORD '<generate one>';`
   Use a password manager to generate it. Do not reuse it, and do not paste it into chat, issues
   or documents.
5. Connection details → **un-check "Connection pooling"** (direct host) → copy two URLs and change
   the scheme to `postgresql+psycopg://`. Keep `?sslmode=require`.
   - migration URL: owner role.
   - app URL: `trace_app` and the password from step 4.
6. Generated credentials: two database URLs. Store them **only** in step 4 below and, for the app
   URL, in step 5.
7. Billing risk: none on Free. When compute hours run out, Neon suspends the compute instead of
   charging.

### 4. GitHub: staging environment secrets (mandatory for Track B)
1. https://github.com/wassimati/Trace/settings/environments → **New environment** `staging`.
   Optionally add yourself as a required reviewer, so every run needs a click.
2. Add secrets `TRACE_STAGING_MIGRATION_DATABASE_URL` and `TRACE_STAGING_DATABASE_URL`.
3. Actions → **Staging database (manual)** → Run workflow on `develop`, migrate = false. Every
   line must say PASS. Then run it again with migrate = true.
4. Tell Claude (or Wassim) "staging DB provisioned". Next, run the platform suite and the smoke
   scripts against it from a local machine, without printing URLs.

### 5. Render: staging service (after TEN-02; separate workspace recommended)
1. **Use a separate Render workspace** (Dashboard → workspace menu → New workspace) if Render allows
   one on Free. If not, wait until after judging: the 750 Free hours are shared per workspace,
   and running out suspends the public demo too.
2. New → Web Service → repository → branch: the reviewed release candidate (never `main`) → Docker
   → **Free** → region **Frankfurt**. This step needs the staging image (postgresql-and-workers.md,
   "Not done yet").
3. Environment:
   - `TRACE_ENV=production`
   - `TRACE_FEATURE_API_V2=true`
   - `TRACE_DATABASE_URL` = app URL (secret)
   - OIDC variables from TEN-02
   - **not** `TRACE_DEV_AUTH`, **not** the migration URL, **not** a Gemini key.
4. Auto-Deploy: No. Health check `/api/health`.

### 6. Optional, only when needed
| Service | When | URL | Plan | Credentials go to |
|---|---|---|---|---|
| Identity: Zitadel Cloud or Auth0 | TEN-02 (Aya 1 decides) | https://zitadel.com · https://auth0.com | Free | Render staging env (client secret) |
| Sentry | errors on staging | https://sentry.io | Developer (free) | Render env (DSN) |
| Grafana Cloud | PLT-06 metrics/traces | https://grafana.com | Free | Render env (OTLP token) |
| Gemini key | only after a team decision on the EU terms (providers.md) | https://aistudio.google.com | free tier, **no billing** | Render env `GEMINI_API_KEY`, never the frontend |

**Do not create:** Redis, Kafka, R2, Railway or Oracle accounts. None of them is needed now
(architecture.md).
