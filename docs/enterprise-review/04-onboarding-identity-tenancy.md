# 04 — Onboarding (§10), identity & permissions (§11), multi-tenancy (§12)

Design proposals only. Nothing here exists in the code today (see 01 §3).

## 1. Onboarding — improved flow

The proposed 12-step flow front-loads administration. Small companies abandon onboarding when
value appears late. Reorder to **"value in the first session"**:

1. **Sign up → organisation** (name, country, timezone, currency). 1 screen.
2. **Import the network** from templates (CSV/XLSX): locations, vehicles, drivers, legs
   (with dates), consignments, hub cut-offs. Or start from the demo network.
3. **Validation report**: every row error in plain language (unknown location, reefer cargo on
   a dry vehicle, a driver scheduled on two legs at once, overlapping legs). Reuse
   `engine/validator.py:validate_world` + the dependency graph cycle check.
4. **Preview**: the dependency graph + a "fragility scan" of the imported day (which single
   vehicle failure would cost most). This is the first "wow", before inviting anyone.
5. **Activate** → immutable world version v1 (content-hashed).
6. **Invite colleagues, assign roles** — after the value is visible.
7. **Connect telematics/TMS** (optional, later): positions, remaining driving time,
   status updates.

Settings worth supporting from day one: timezone per location (not per org), currency per
org, cost model per org (penalties are contract-specific), operational rules (turnaround,
transfer processing, max hold) per org. **Defer**: multi-currency within one org,
subcontractor marketplaces, shared resources across orgs.

Branches/regions: model as **sites** inside one organisation with a site attribute on
resources, not as separate tenants — dispatchers recover across branches, which is the
whole point of network-level recovery. Subcontractors/external drivers: a `contractor`
flag on vehicle/driver with their own availability windows; no login for them initially.

## 2. Roles and permissions

The proposed list is close. Changes: merge **Fleet Manager** into Operations Manager for SMBs
(make it a permission set, not a role); add **Customer Service (read-only + notes)**; keep
**Driver** out of the MVP (a driver app is a separate product surface with GDPR weight).
**Platform Administrator** gets *no* tenant data access by default: support access is a
time-boxed, tenant-approved, audited grant ("break-glass").

| Permission | Owner | Ops manager | Dispatcher | Analyst | Customer service |
|---|---|---|---|---|---|
| Org settings, billing, members | ✓ | – | – | – | – |
| Import/edit network | ✓ | ✓ | – | – | – |
| Report incident, run simulations | ✓ | ✓ | ✓ | – | – |
| Create recovery proposal | ✓ | ✓ | ✓ | – | – |
| Approve recovery ≤ threshold € | ✓ | ✓ | ✓ (configurable) | – | – |
| Approve recovery > threshold € | ✓ | ✓ | – | – | – |
| See cost model / € figures | ✓ | ✓ | configurable | ✓ | – |
| Reports, benchmark | ✓ | ✓ | ✓ | ✓ | – |
| Audit log | ✓ | ✓ | – | – | – |

Implementation: **RBAC with permission strings** (`recovery.approve`, `costs.read`, …) stored
per role, roles configurable per org; **two ABAC attributes only** where needed: `site_ids`
(branch scope) and `approval_limit_eur`. A full policy engine (OPA/Cedar) is not justified at
this scale.

## 3. Authentication options

| Option | For | Against | Verdict |
|---|---|---|---|
| Keycloak (self-hosted) | OIDC/SAML, MFA, SSO, Organizations (preview v25, targeted full in v26 — re-verify) | JVM service to run, upgrade and secure; heavy for 4 people | Good for enterprise phase |
| Authentik | Lighter UX, OIDC | Tenancy is an alpha enterprise/licensed feature (re-verify) | Not for multi-tenant core |
| Managed (Auth0 / Clerk / WorkOS) | Organizations, invitations, MFA out of the box; least ops | Cost at scale; vendor lock-in; data residency to check | **Recommended for MVP SaaS** (free tiers: Auth0 5 orgs, Clerk 100 orgs, WorkOS 1M MAU; SSO priced per connection) |
| App-native (FastAPI + password hashing + sessions) | Full control, no vendor | Security burden (MFA, recovery, breach handling) is real | Only for the hackathon sandbox |

Recommendation: **OIDC everywhere** (the app is a relying party; tokens validated in one
FastAPI dependency); start on a managed provider; keep the provider behind an `IdentityPort`
so moving to Keycloak for an enterprise/on-prem customer is a config change. Browser:
HTTP-only secure cookies (BFF pattern) rather than tokens in JS. Service identities for
connectors: per-tenant API keys (hashed, scoped, rotatable).

## 4. Multi-tenancy

| Model | Isolation | Ops cost | Fit |
|---|---|---|---|
| Shared tables + `tenant_id` (pool) | Logical; relies on code + RLS | Lowest | **Default** |
| Schema per tenant | Better blast radius | Migrations × N | No: worst of both at small N |
| DB per tenant (silo) | Strongest, per-tenant backup/restore | Highest | For a regulated enterprise tenant later |
| Bridge (pool by default, silo on demand) | Per tier | Medium | **Target model** (AWS SaaS Lens "bridge") |

**Defence in depth with PostgreSQL RLS**: every tenant table has `tenant_id NOT NULL`,
`ENABLE` **and** `FORCE ROW LEVEL SECURITY`, policy `tenant_id =
current_setting('app.tenant_id')::uuid`; the app connects as a non-owner role without
`BYPASSRLS` (owners and superusers bypass RLS otherwise). The tenant is set per
transaction (`SET LOCAL`), never per connection (pool reuse).

Tenant context propagation:

| Hop | Mechanism |
|---|---|
| HTTP | derived from the authenticated principal's org claim — **never** from a path/body id |
| Services | explicit `TenantContext` argument/contextvar; repository functions require it |
| Background jobs | `tenant_id` is a mandatory field of every job payload; worker sets `SET LOCAL` before any query |
| Events (if a broker is ever added) | `tenant_id` header + partition key |
| Cache keys | `t:{tenant_id}:…` prefix enforced by one helper |
| AI tool calls | tools are closures bound to one tenant's world snapshot; the model never passes a tenant id |
| Simulation snapshots | content hash includes `tenant_id`; stored under the tenant |
| Object storage | `tenants/{tenant_id}/…` prefix + bucket policy |
| Audit log | append-only, `tenant_id` + actor + action + before/after hashes |

Identifier manipulation: use random UUIDs externally; every lookup is `(tenant_id, id)`;
cross-tenant ids answer 404 (TRACE already does this for sessions — keep the pattern).

**Automated isolation tests**: a pytest fixture creates two tenants with identical data;
a parametrised test hits every route as tenant A with tenant B's ids and expects 404; a DB
test connects as the app role without `SET LOCAL` and expects zero rows; a job test runs a
worker with a mismatched tenant and expects failure.
