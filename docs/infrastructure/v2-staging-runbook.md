# V2 private staging: exact steps (prepared 2026-12-06, nothing created)

Status: **prepared, not executed.** No account was created, no service was deployed and nothing was
bought. The public V1 demo (`trace-demo`, https://trace-demo-mf8k.onrender.com, branch `main`) is
not touched by any step below. Earlier research: `providers.md`, `postgresql-and-workers.md`,
`staging-image.md`, `human-setup-guide.md` §3–§5. This page supersedes §3–§5 of the human setup
guide where they differ: the baseline now needs login variables (TEN-02) and a migration role.

**Gate before step 4 (the Render service):** the V2 release candidate must be reviewed and merged
into `develop` (CLAUDE.md §7). Deploying the provisional `integration/v2-shared` branch would
publish unreviewed and unfinished V2 functionality. Steps 1–3 can be done earlier: they create
only a private database and secrets.

## What was verified locally (2026-12-06, `integration/v2-shared` @ 944d081)

The staging image (`docker build --build-arg TRACE_UV_GROUPS=platform .`, 617 MB) was run against
a fresh PostgreSQL 16 database on the local compose network, with the production settings
(`TRACE_ENV=production`, no dev identity), in every mode:

| Mode (`TRACE_PROCESS_MODE`) | Result |
|---|---|
| `migrate` (as `trace_migrator`) | exit 0, schema at `0007_merge_identity_outbox` |
| `api` (as `trace_app`) | `/api/health` 200, `/api/v2/health` 200, `/api/v2/me` **503 DISABLED** without OIDC settings (fails closed) |
| `worker`, queues `cpu io` | both workers started (two `worker.started` lines), supervised |
| `combined` | API and both workers started; same answers as `api` |

The image's own `CMD` is the v1 demo command. Staging must set the command to
`sh /app/ops/staging/start.sh`; without it, `TRACE_PROCESS_MODE` is ignored and the container
just serves the API (observed: a `migrate` container that never exits).

### Measured CPU and memory (`docker stats`, Docker VM with 8 CPUs, no limits)

| Container | Idle memory | Under load: 12 v1 demo runs, 3 at a time |
|---|---|---|
| `api` | 96 MiB | peak 97 MiB, peak CPU 297 %, 12/12 completed, p50 1.09 s (one run 32.7 s, cause not investigated) |
| `worker` (cpu + io) | 128 MiB | not loaded separately |
| `combined` | 207 MiB | peak 220 MiB, peak CPU 103 %, 12/12 completed, p50 1.02 s, max 1.60 s |
| local platform: worker-cpu / worker-io | 70 / 67 MiB | after the V2 journey (3 recover analyses, 4 import validations) |
| local only: Keycloak / Grafana / Prometheus / PostgreSQL | 608 / 102 / 33 / 64 MiB | not part of the Render service |

`docker stats` samples about every 2 s, so short peaks can be missed. The measurements at
Render-Free-like limits (512 MB, 0.1 CPU) in `staging-image.md` remain the reference for sizing:
`combined` fits demo-sized and 50-vehicle networks, not 250-vehicle ones; CPU is the real limit.

## 1. Neon (database) — about 10 minutes

1. https://console.neon.tech → sign in with GitHub. **Plan: Free** (no card is asked for).
2. New project `trace-staging`, PostgreSQL **16**, region **AWS Europe Central 1 (Frankfurt)**.
   Compute: min = max = **0.25 CU**, scale-to-zero on.
3. Generate two passwords in a password manager (32+ characters, letters and digits only to avoid
   URL escaping). Do not paste them into chat, issues or documents.
4. SQL Editor, as the project's owner role, run the statements of `ops/postgres/roles.sql` with the
   two passwords filled in by hand:
   ```sql
   CREATE ROLE trace_migrator LOGIN PASSWORD '<migrator password>';
   CREATE ROLE trace_app LOGIN NOBYPASSRLS NOSUPERUSER NOCREATEDB NOCREATEROLE PASSWORD '<app password>';
   GRANT CREATE ON DATABASE neondb TO trace_migrator;
   GRANT ALL ON SCHEMA public TO trace_migrator;
   ```
   `roles.sql` also gives `trace_migrator` `BYPASSRLS`. **Not verified on Neon:** whether its
   owner role may grant `BYPASSRLS`. Try `ALTER ROLE trace_migrator BYPASSRLS;`. If Neon refuses,
   leave it off: the migrations create and own the tables, and table owners are subject to RLS only
   because of `FORCE`. The preflight (step 2) shows whether migrating works; it also fails if
   `trace_app` is a member of a bypassing role such as `neon_superuser`.
   The app role must never own tables and never get `BYPASSRLS` (CLAUDE.md §6).
5. Connection details → **direct connection** (pooling off; the pooled endpoint is not tested with
   `SET LOCAL`/advisory locks) → build two URLs with the scheme `postgresql+psycopg://` and keep
   `?sslmode=require`:
   - migration URL: user `trace_migrator`
   - app URL: user `trace_app`

## 2. GitHub (secrets and the database check) — about 5 minutes

1. https://github.com/wassimati/Trace/settings/environments → New environment **`staging`**, with
   yourself as required reviewer.
2. Environment secrets: `TRACE_STAGING_MIGRATION_DATABASE_URL`, `TRACE_STAGING_DATABASE_URL`.
3. Actions → **Staging database (manual)** (`.github/workflows/staging-db.yml`) → run on `develop`
   with migrate = false (preflight: `scripts/check_postgres_target.py` checks roles, RLS bypass,
   TLS and transaction semantics), then with migrate = true. Every line must say PASS. This is the
   only place migrations run against Neon; the Render service never migrates.

   **Prerequisite, not met yet:** the workflow file is only on `feat/v2-wassim-cloud-infra` (#18).
   GitHub lists a manual (`workflow_dispatch`) workflow only once the file is on the default branch,
   which is `main`. So #18 must be reviewed and reach `develop` and then `main` through the normal
   release PR. Until then, the same checks run from a trusted laptop:
   `TRACE_DATABASE_URL=… TRACE_MIGRATION_DATABASE_URL=… uv run --directory backend --group platform python ../scripts/check_postgres_target.py`
   (then `alembic upgrade head` with the migration URL, then the check again). Paste the URLs into the
   shell from the password manager, not into a file that is committed.

## 3. Login provider for staging (TEN-02, Aya 1's decision) — needed before step 4

Keycloak runs only in the local compose profile. A hosted staging needs a hosted OpenID provider
on a free plan; Aya 1 chooses between the two below. Without one, every V2 page that needs a
user answers 503 DISABLED, which is the safe default.

What TRACE requires (from `backend/app/identity/oidc.py`, valid for any provider):
authorization-code flow with PKCE S256; discovery at `<issuer>/.well-known/openid-configuration`
(the issuer it lists must equal `TRACE_OIDC_ISSUER`, trailing slash ignored); ID token signed
RS256 or ES256 with `aud` = the client id and a `nonce`; the display name is taken from `name`,
then `preferred_username`, then `email`. The client secret is sent **in the request body**
(`client_secret_post`); an empty secret means a public PKCE-only client, which also works.
Redirect URI, exactly: `https://<staging service>.onrender.com/api/v2/auth/callback`.

Comparison against these requirements, with sources:
[auth-provider-comparison.md](auth-provider-comparison.md). Both providers meet the technical
requirements. **Recommendation: Zitadel Cloud Free, EU region** (region chosen at creation, DPA
covers the free plan, no inactivity deletion found). Open points a human must check at signup:
whether Zitadel asks for a payment card (its pricing detail lists "Payment Method: Credit Card"
for every tier: if a card is required, stop, and use Auth0 instead); the live discovery document.
Auth0's main risk: an inactive Free tenant is deleted after 150 days without recovery, and its
apps may default to HS256 (TRACE accepts only RS256/ES256).

Console labels below are as documented by the providers; they were not clicked through for
this page (no account was created).

**Option A, Zitadel Cloud (Free):**
1. https://zitadel.com → sign up → create an instance (region: EU if offered).
2. Create a project `trace-staging` → New application → type **Web**.
3. Authentication method: **CODE** with the client secret sent by **POST** (or **PKCE**, no
   secret: then leave `TRACE_OIDC_CLIENT_SECRET` empty).
4. Redirect URI as above; post-logout URI `https://<staging service>.onrender.com/`.
   Leave development mode off (it would allow http redirects).
5. Copy client id (and secret, shown once) into the password manager. Issuer = the instance
   domain, `https://<instance>.zitadel.cloud`.
6. Users → create 2–3 synthetic users (no real names or customer addresses). Login settings:
   switch off "Register allowed" and "External IDP allowed" (only these users may sign in).
7. The ID token carries `preferred_username`, which TRACE uses when `name` is absent; to get
   `name`, enable "User Info inside ID Token" on the application.

**Option B, Auth0 (Free):**
1. https://auth0.com → sign up → tenant in region **EU**.
2. Applications → Create → **Regular Web Application**.
3. Settings → Allowed Callback URLs = the redirect URI; Allowed Logout URLs = the service root;
   Credentials → Authentication Method **Client Secret (Post)**.
4. Advanced settings → OAuth → JSON Web Token signature algorithm **RS256**.
5. Issuer = `https://<tenant>.eu.auth0.com/` (the Domain in Settings). Copy client id and secret
   into the password manager.
6. User Management → Users → 2–3 synthetic users; switch off social connections not needed.

Either way `TRACE_OIDC_ISSUER`, `TRACE_OIDC_CLIENT_ID` and `TRACE_OIDC_CLIENT_SECRET` go only
into the Render environment (step 4), never into a file, issue or chat. Check before step 4:
open `<issuer>/.well-known/openid-configuration` in a browser; it must list `S256` under
`code_challenge_methods_supported` and the same `issuer`.

## 4. Render staging service — after the gate above

1. Use a **separate Render workspace** (Free hours are shared per workspace; running out would
   suspend the public demo). If a second workspace is not offered on Free, wait until after judging.
2. New → Web Service → this repository → branch `develop` (never `main`) → Runtime **Docker**,
   Dockerfile `./Dockerfile`, **Instance type Free**, region **Frankfurt**, **Auto-Deploy: No**.
3. Docker command: `sh /app/ops/staging/start.sh`. Health check path: `/api/health`.
4. Environment (secrets marked *):

   | Variable | Value |
   |---|---|
   | `TRACE_UV_GROUPS` | `platform` (build argument; check the build log for `--group platform`) |
   | `TRACE_PROCESS_MODE` | `combined` |
   | `TRACE_WORKER_QUEUES` | `cpu` (no io job needs to run on staging yet; saves about 60 MiB) |
   | `TRACE_ENV` | `production` |
   | `TRACE_FEATURE_API_V2` | `true` |
   | `TRACE_DATABASE_URL` * | app URL (`trace_app`) |
   | `TRACE_SESSION_SECRET` * | `openssl rand -base64 48`, generated locally, pasted once |
   | `TRACE_OIDC_ISSUER`, `TRACE_OIDC_CLIENT_ID`, `TRACE_OIDC_CLIENT_SECRET` * | from step 3 |
   | `TRACE_OIDC_REDIRECT_URI` | `https://<staging service>.onrender.com/api/v2/auth/callback` |
   | `TRACE_METRICS_ENABLED` | `false` (no scraper on Render Free; `/metrics` stays off) |
   | `TRACE_ORG_CREATOR_APPROVAL_LIMIT_MINOR` | `500000` (€5,000, EUR): **synthetic staging only** (D-85 direction approved 2026-12-12; not a production business policy). Unset = nobody in a new organization can approve or delegate approval (default deny) |

   **Never set:** `TRACE_MIGRATION_DATABASE_URL`, `TRACE_DEV_AUTH`, `GEMINI_API_KEY` or
   `TRACE_LLM_ENABLED=true` (hosted Gemini stays off until the provider terms are checked, D-87;
   local testing only: `gemini-local.md`), `TRACE_LLM_RECORD_PATH`/`TRACE_LLM_REPLAY_PATH`, any paid add-on, Redis or Kafka (`architecture.md` §4: no
   demonstrated requirement; PostgreSQL holds jobs, outbox and locks).
5. Before each rollout: run step 2.3 with migrate = true for the commit you deploy, then
   Manual Deploy → that commit.
6. Check after deploy: `/api/health` 200, `/api/v2/health` 200, sign-in redirects to the provider,
   and an import → activate → incident → analysis → approval with test accounts (the local journey
   in `docs/implementation/SHARED_BASELINE.md`). Migration head must be the merged release's head: `0009_llm_daily_quota` (#46), `0010_safety_envelope_analysis` (with #48), `0011_llm_budget_visibility` (with #50).
   Without `GEMINI_API_KEY` the AI endpoints (why-not, attribution, my-plan, intake, copilot) answer
   from the deterministic rules and the engine only; that is the expected staging state.
   With #50, "Find fixes with AI" (D-91) still works and says "No AI model is set up, so only
   TRACE's own search ran": also expected. The combined process runs the `cpu` queue, which
   handles `analysis.recover_ai`.

## What stays unchanged

- `trace-demo` (V1, `main`, Render Free): no setting, branch or variable changes.
- No purchases: Neon Free and Render Free only; both suspend instead of charging.
