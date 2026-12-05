# Sign-in and teams, locally (TEN-01, TEN-02, TEN-03)

The demo, "Report a breakdown" and the workspace need no account. Accounts are for the team
platform: your own organization, its members and what each member may do.

## Just want to see it? Practice mode

Open "Your team" and click **Try it with sample data**. Sign-in, creating a team and adding
people are already filled in with sample data (Semicolon Logistics, Dana, Omar, Sam, Lea), so
each step is one click. It is labelled "Practice" on every screen, lives only in that browser
tab and is never sent to the server. Nothing below is needed for it.

## What you need (real accounts)

- Docker (for PostgreSQL and the local Keycloak).
- The backend and frontend as usual (`make dev`).

## Steps

1. Start PostgreSQL with the migrations, and the local Keycloak:

   ```bash
   docker compose --profile platform --profile auth up -d
   ```

   Keycloak runs on http://localhost:8080 with the realm `trace` (`ops/keycloak/`).

2. In `.env` (copy of `.env.example`) set:

   ```bash
   TRACE_FEATURE_API_V2=true
   TRACE_DATABASE_URL=postgresql+psycopg://trace_app:change-me-local-only@localhost:5432/trace
   TRACE_OIDC_ISSUER=http://localhost:8080/realms/trace
   TRACE_OIDC_CLIENT_ID=trace-web
   TRACE_OIDC_REDIRECT_URI=http://localhost:5173/api/v2/auth/callback
   TRACE_SESSION_SECRET=<python -c "import secrets; print(secrets.token_urlsafe(48))">
   ```

3. `make dev`, open http://localhost:5173/account and click **Sign in**. Use `dana`,
   `omar` or `lea` with the password `change-me-local-only` (synthetic, local only), or click
   **Register** on the login page to create your own account.

4. As Dana, create an organization: you become its **Admin**. To add Omar, he signs in once
   and sends you the user ID shown on his "Your team" page; open **Manage members**, paste the
   ID, pick a role (Admin, Planner, Approver, Viewer) and save.

## How it works

- Login: OpenID Connect authorization code + PKCE. The backend (BFF) handles the provider; the
  browser only ever holds an HttpOnly `trace_session` cookie. Only its SHA-256 is stored.
- Roles are presets in the members screen: the server stores and checks **permissions**
  (`backend/app/domain/v2/tenancy.py`). An admin can never give more than they hold, never edit
  their own membership and never edit someone with more rights; every change is audited.
- Sign out ends the TRACE session. The Keycloak session stays open (single sign-on), so
  "Sign in" right after may not ask for the password again.
- Without the settings above, sign-in answers "not set up" (503) and nobody gets in.

## Production

The provider is not chosen yet (ADR 0006: EU data residency). Any OpenID Connect provider
works by setting `TRACE_OIDC_*`; a confidential client also sets `TRACE_OIDC_CLIENT_SECRET` in
the secret store. Never import `ops/keycloak/trace-realm.json` anywhere shared.
