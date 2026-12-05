# Security and tenancy

Status: **designed, not implemented**, except the identity port (`backend/app/identity/port.py`)
and migrations scaffold (`backend/migrations/`), which are foundation work in progress.
Decision record: [ADR 0006](../adr/0006-identity-tenancy-rls.md).

The anonymous demo is outside this model: it keeps random opaque session ids, SQLite,
session TTL and rate limits, and only synthetic data. Nothing in the demo can read tenant
data, and the demo is never a tenant.

## Layers of isolation

```mermaid
flowchart LR
  req["HTTP request"] --> authn["AuthN: BFF cookie session<br/>OIDC via IdentityPort"]
  authn --> ctx["TenantContext from principal<br/>and server-side membership check"]
  ctx --> authz["AuthZ: permission string,<br/>site scope, approval limit"]
  authz --> repo["Repository: WHERE tenant_id AND id"]
  repo --> tx["Transaction: SET LOCAL app.tenant_id"]
  tx --> rls["PostgreSQL RLS<br/>ENABLE + FORCE"]
  ctx --> job["Job payload tenant_id"] --> tx
  ctx --> keys["Cache, file and log keys<br/>prefixed by tenant"]
  ctx --> tools["AI tools bound to one snapshot"]
```

The tenant is derived from the authenticated principal and a membership lookup on every
request. A tenant id in a path or body is never trusted on its own; a request for another
tenant's object answers `404` without revealing whether it exists.

## Identity and sessions

- OIDC authorization code flow with PKCE, performed by the API (BFF). Tokens stay
  server-side; the browser gets a session cookie with `Secure`, `HttpOnly` and `SameSite`
  (`Lax` by default; `Strict` where the flow allows).
- State-changing requests require the cookie plus a CSRF defence (SameSite plus an
  anti-CSRF header checked by the API).
- The identity provider is chosen after an EU data-residency check. Switching providers
  requires migrating identities and MFA enrolment.
- **No production bypass.** The development identity is available only when `TRACE_ENV` is
  `dev` or `test`; the application refuses to start if it is enabled elsewhere, and a test
  asserts this.

## Database roles

| Role | Purpose | Properties |
|---|---|---|
| `trace_migrator` | Owns schema objects; runs Alembic migrations | Used only by the `migrate` job; never by the API or workers |
| `trace_app` | Runtime role for API and workers | `NOSUPERUSER`, `NOBYPASSRLS`, not the owner of any table, no DDL; `INSERT, SELECT` only on `audit_entry` |

Because `trace_app` is neither owner nor superuser and RLS is forced, every query by the
application is filtered by policy, even if the query forgets its `tenant_id` filter.

## Row-level security policy

Applied by migration to every tenant-owned table:

```sql
ALTER TABLE vehicle ENABLE ROW LEVEL SECURITY;
ALTER TABLE vehicle FORCE ROW LEVEL SECURITY;

CREATE POLICY tenant_isolation ON vehicle
  USING (tenant_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)
  WITH CHECK (tenant_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid);
```

- `current_setting(..., true)` returns `NULL` or an empty string when no tenant is set; the
  `NULLIF` turns both into `NULL`, the comparison is never true, and the query sees **no
  rows** (fail closed) instead of erroring or leaking.
- `WITH CHECK` stops inserts or updates that would move a row into another tenant.
- A migration test lists every table with a `tenant_id` column and fails if any lacks
  `ENABLE`, `FORCE` or the policy.

## Transaction-scoped tenant context

```sql
BEGIN;
SET LOCAL app.tenant_id = '<tenant uuid from TenantContext>';
-- all queries of this unit of work
COMMIT;  -- the setting ends with the transaction
```

- The tenant is set with `SET LOCAL` (or `set_config('app.tenant_id', $1, true)`) at the
  start of **every** transaction, never with session-level `SET`. When the connection
  returns to the pool, no tenant context remains.
- The session factory refuses to open a tenant transaction without a `TenantContext`.
- Workers set the tenant from the job row before reading any tenant data.
- Claiming jobs needs to see queued jobs of every tenant. This uses a narrow claim path that
  returns only job id, tenant id and fencing token (for example a dedicated claim function
  or a queue table without business payload). `trace_app` never receives `BYPASSRLS` for it.
  The exact mechanism is fixed by the PLT job ticket and documented in
  [jobs-and-events.md](jobs-and-events.md).

## Authorisation: RBAC plus two attributes

Permission strings (initial set):

| Permission | Allows |
|---|---|
| `network:read` | Read network records, snapshots and graphs |
| `network:write` | Create or edit network records |
| `import:run` | Upload, validate and commit imports |
| `snapshot:activate` | Make a compiled snapshot the active one |
| `incident:report` | Report or confirm incidents |
| `analysis:run` | Start runs, scans and what-if analyses |
| `decision:approve` | Approve a plan, within site scope and approval limit |
| `org:admin` | Members, roles, settings, connectors |

Attributes on the membership:

- **Site scope** — a set of site ids (empty means all sites). A plan touching a site outside
  the scope cannot be approved by that member.
- **Approval limit** — an integer in **minor units** of the tenant currency. Approval is
  refused when the plan's evaluated cost exceeds it.

Default roles (editable per organisation; driver access is not part of v1):

| Role | Permissions |
|---|---|
| Owner | all, including `org:admin` |
| Operations manager | all except `org:admin` |
| Dispatcher | `network:read`, `incident:report`, `analysis:run`, `decision:approve` (limit set per member) |
| Analyst | `network:read`, `analysis:run` |
| Customer service | `network:read` (cost figures hidden) |

Permission checks happen in one dependency before the handler and again inside the
approval transaction (see [jobs-and-events.md](jobs-and-events.md#atomic-approval)).

## Platform administrators

A platform administrator has **no default access to tenant data**. Support access is a
break-glass grant: requested with a reason, approved by a tenant owner, limited in time,
read-only unless stated otherwise, and every access is written to the tenant's audit log.

## Scoping beyond SQL

| Surface | Rule |
|---|---|
| Jobs | `tenant_id` is mandatory in every job; the worker sets `SET LOCAL` before work |
| SSE streams | Opening a stream re-checks session, membership and permission; job ids of other tenants answer `404` |
| Caches | Keys are built by one helper; content results are keyed by snapshot hash, which includes the tenant |
| Files (imports) | Stored under a tenant prefix; file names are never used as paths |
| Logs | Contain tenant, request, job and correlation ids; never incident free text, tokens or credentials at info level |
| AI tools | Read-only closures bound to one snapshot; the model never passes a tenant id; real tenant data is never sent to the Gemini free tier ([ADR 0009](../adr/0009-ai-baseline-retention.md)) |
| Provider adapters | Fixed allow-listed hosts (no user-supplied URLs, SSRF guard); per-tenant credentials encrypted at rest |
| Driver links | Signed, expiring, single-purpose tokens that reveal only the driver's changed work |

## Required negative tests

These must exist and pass before any tenant feature is called implemented. They live with
the backend tests (isolation suite owned by Aya 2, RES-\*, with Wassim, PLT-\*).

| Area | Test |
|---|---|
| Privilege escalation | A dispatcher cannot call `org:admin` routes, grant itself a role, raise its approval limit or approve above it; a customer-service member cannot see costs |
| IDOR | Two tenants with identical data; every route called as tenant A with tenant B's ids answers `404`, for reads and writes |
| Pooled-connection leakage | Run a transaction for tenant A, return the connection, reuse it without setting context: zero rows. Reuse it for tenant B: only B's rows |
| No context | A query as `trace_app` without `SET LOCAL` returns zero rows; an insert fails the `WITH CHECK` |
| Role properties | `trace_app` is not owner, not superuser, has `NOBYPASSRLS`; every tenant table has `ENABLE` and `FORCE` |
| Jobs | A job whose payload tenant differs from its row tenant fails; a worker never reads another tenant's rows while processing a job |
| SSE streams | Tenant A cannot open or resume (`Last-Event-ID`) a stream of tenant B's job; a revoked membership ends the stream |
| Imports | A file committed by tenant A cannot be read, re-committed or referenced by tenant B; an import cannot reference another tenant's sites or vehicles |
| Dev identity | Starting with the dev identity and `TRACE_ENV` other than `dev` or `test` fails |
| Audit | `trace_app` cannot `UPDATE` or `DELETE` audit entries |
