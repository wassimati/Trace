# ADR 0006 — Identity, tenancy and row-level security

- Status: Accepted (identity provider choice still open)
- Date: 2026-12-05
- Details: [architecture/security-tenancy.md](../architecture/security-tenancy.md)

## Context

TRACE has no user accounts today. The anonymous demo uses random opaque session ids sent in
a header, and cross-session ids answer 404. The target product serves several organisations
(tenants) from one deployment, with roles, site scope and approval limits. A data leak
between tenants would end the product. The team has four people and cannot run a security
team, so isolation must not rely on every query being written correctly.

## Decision

### Identity

1. Authentication uses **OIDC** behind an `IdentityPort` (`backend/app/identity/port.py`,
   foundation branch). TRACE is a relying party; it maps the provider subject to a TRACE
   user and loads memberships and permissions from its own tables.
2. The **provider is chosen later**, after an EU data-residency check of the candidates.
   No paid commitment is made by this ADR.
3. Browser sessions use a **BFF pattern**: the API holds tokens server-side and the browser
   receives a `Secure`, `HttpOnly`, `SameSite` cookie. Tokens are never stored in JavaScript.
4. **No production authentication bypass.** A development identity exists only when
   `TRACE_ENV` is `dev` or `test`; startup fails if it is enabled in any other environment.

### Tenancy

5. **Shared tables with `tenant_id NOT NULL`** on every tenant-owned row, tenant-aware
   foreign keys and unique constraints (`UNIQUE (tenant_id, external_id)`, composite FKs on
   `(tenant_id, id)`).
6. **PostgreSQL row-level security** on every tenant table, with `ENABLE` and `FORCE`, and
   a policy on `current_setting('app.tenant_id')`.
7. The application connects as **`trace_app`**: not the table owner, `NOBYPASSRLS`, no DDL.
   Migrations run as a separate **`trace_migrator`** role.
8. The tenant is set with **`SET LOCAL` inside each transaction**, so a pooled connection
   never carries one tenant's context into another request. Missing context returns no rows
   (fail closed).
9. The tenant comes from the authenticated principal and a server-side membership check,
   **never** from a path or body parameter alone. Cross-tenant ids answer 404.

### Authorisation

10. RBAC with permission strings (`network:read`, `network:write`, `import:run`,
    `snapshot:activate`, `incident:report`, `analysis:run`, `decision:approve`,
    `org:admin`), plus two attributes: **site scope** and an **approval limit in minor
    currency units** of the tenant currency.
11. A **platform administrator has no default access to tenant data**. Support access is a
    time-boxed, audited break-glass grant.

## Consequences

- Isolation holds even when an application query forgets its `tenant_id` filter.
- Every job payload, SSE stream, cache key, file key, log context and AI tool is scoped by
  tenant; this is tested, not assumed (negative test list in the details document).
- Workers must set tenant context per job before reading tenant data; claiming jobs across
  tenants needs a narrow path that does not grant `BYPASSRLS` to `trace_app`.
- The demo keeps its own session model and SQLite store; it is not a tenant.
- Moving between identity providers needs explicit migration of identities and MFA
  enrolment; it is not a configuration switch.

## Alternatives rejected

| Alternative | Why rejected |
|---|---|
| Schema per tenant | Migrations multiplied by tenant count; weak benefit at small scale |
| Database per tenant by default | Highest operating cost; kept as a later option for a regulated enterprise tenant |
| Application-only filtering, no RLS | One missed filter leaks data |
| App-native passwords and MFA | Security burden (recovery, breach handling, MFA) is too large for the team |
| Tokens in browser storage | Exposed to script injection; BFF cookies avoid it |
| Policy engine (OPA, Cedar) | Not justified for RBAC plus two attributes |

## Revisit criteria

- An enterprise customer requires a dedicated database or on-premises identity provider.
- Authorisation rules grow beyond RBAC plus site scope and approval limit.
- The chosen provider fails the data-residency check or its terms change.
