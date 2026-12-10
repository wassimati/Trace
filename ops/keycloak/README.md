# Local Keycloak (TEN-02, development only)

`trace-realm.json` is imported by the `auth` compose profile. It defines the realm `trace`,
the public client `trace-web` (authorization code + PKCE S256, no client secret) and three
synthetic users: `dana`, `omar`, `lea`, all with the password `change-me-local-only`.
Self-registration is on: the login page shows "Register", so a judge can create their own
account (no email check, local only).

These users and the password are **local placeholders**, like the PostgreSQL defaults in
`compose.yaml`. Never import this realm into a shared or public deployment. The production
provider is still open (ADR 0006); TRACE talks to any OpenID Connect provider through the
`TRACE_OIDC_*` settings. Setup: `docs/identity-local.md`.
