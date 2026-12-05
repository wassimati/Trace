# TRACE infrastructure

Owner: Wassim (PLT-07 and the V2 platform). Verified **2026-12-05**. Provider facts were read from
official pages on that date (links in [providers.md](providers.md)); free tiers change, so
re-check before relying on one.

**Legend used in every page:** **[running]** = deployed and verified · **[implemented]** = in
the repository and tested, not deployed · **[proposed]** = design only · **[deferred]** = not
needed now.

| Page | Contents |
|---|---|
| [current-state.md](current-state.md) | What exists today: public deployment evidence, component inventory, measured resources |
| [providers.md](providers.md) | Provider research: compute, PostgreSQL, workers, Redis, Kafka, identity, observability, Gemini, storage |
| [architecture.md](architecture.md) | Strategies A–D, decision matrix, selected topology, diagrams, networking, security, failure analysis |
| [postgresql-and-workers.md](postgresql-and-workers.md) | Managed PostgreSQL setup, roles and RLS, pooling, the preflight, worker hosting |
| [environment-variables.md](environment-variables.md) | Every setting, which service gets it, which are secret |
| [human-setup-guide.md](human-setup-guide.md) | The account steps only a person can do, in dependency order |
| [release-and-operations.md](release-and-operations.md) | CI/CD, promotion and rollback, failure tests, cost and capacity planning |

## Decision in one paragraph

Keep **two tracks**. **Track A (public demo) [running]:** the v1 image from `main` on one Render
Free web service, SQLite inside the container, no LLM, no database: verified end to end on
2026-12-05. Nothing in Track B touches it. **Track B (V2 staging) [proposed]:** when production
login exists (TEN-02), run the V2 image as **one** Render Free web service that starts the API
**and** the two job workers, against **Neon Free (Frankfurt, PostgreSQL 16)**; Supabase Free is
the fallback. Workers stay inside the API container because no free host runs an always-on
worker without a payment card, and the PostgreSQL queue keeps its guarantees across the
container's sleep. Redis, Kafka, object storage and a separate observability stack are not
needed and are **deferred**; identity is Aya 1's choice (TEN-02), with Zitadel Cloud or Auth0 as
compatible managed OIDC providers. Expected monthly cost: **$0**.

## Environments

| Environment | Where | Data | Auth | Status |
|---|---|---|---|---|
| Local development | `make dev`; `docker compose --profile platform up` | SQLite + local PostgreSQL (synthetic) | v1 sessions; v2 dev identity (`TRACE_DEV_AUTH`, local only) | [running] |
| Public stable demo | Render `trace-demo`, branch `main` | SQLite in the container (ephemeral), synthetic | anonymous v1 sandbox sessions | **[running]** |
| V2 staging | Render (second service), Neon | managed PostgreSQL, synthetic | OIDC via TEN-02 | [proposed], blocked by TEN-02 |
| Future production | same shape, paid tiers where §cost says so | real customer data only after a privacy review | OIDC | [proposed] |

Never expose the dev identity publicly: `TRACE_DEV_AUTH` is refused when `TRACE_ENV=production`,
and a staging service must run with `TRACE_ENV=production`.

## Team handoff

* **Soultane (AI):** `google-genai` 3.7.0 retries a failed call itself, up to 5 attempts per call,
  unless the client is built with
  `http_options=types.HttpOptions(retry_options=types.HttpRetryOptions(attempts=1))`. So one
  budgeted call in `app/agents/gemini_adapter.py` can send up to five requests inside its 30 s
  timeout. Your module, your call. Also, the Gemini terms allow only paid services for apps
  offered to users in the EEA, Switzerland or the UK (providers.md). Live AI stays off on the
  public demo until the team decides.
* **Aya 1 (identity, TEN-02):** compatible managed OIDC providers with organisations on a free
  plan: Zitadel Cloud (unlimited orgs, EU residency, 100 daily active users) and Auth0 (5 orgs).
  Clerk also works as an OIDC IdP. Keycloak needs about 1.25 GB and does not fit a free host. The
  BFF keeps the same origin, cookie session and `X-TRACE-CSRF`; nothing in this plan changes
  IdentityPort. Network records will need `positioning_deadline` only if #14 is approved.
* **Aya 2 (RES-08, real-API e2e):** the public demo passes a headless run with the installed Chrome
  (`channel: 'chrome'`). Playwright's bundled Chromium does not support macOS 13 on Wassim's
  machine. Ubuntu CI runners are not affected.
