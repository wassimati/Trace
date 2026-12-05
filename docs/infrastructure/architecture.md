# Target architecture

Status labels: **[running]**, **[implemented]**, **[proposed]**, **[deferred]**
([README](README.md)). Nothing here marked [proposed] is deployed.

## 1. What runs today

```mermaid
flowchart LR
  U[Browser] -->|HTTPS| CF[Render edge<br/>Cloudflare]
  subgraph render["Render Free web service 'trace-demo' — branch main  [running]"]
    API[FastAPI + uvicorn<br/>1 process] --> SPA[built React SPA<br/>same origin]
    API --> ENG[deterministic engine<br/>+ recovery search]
    API --> SQL[(SQLite<br/>ephemeral)]
  end
  CF --> API
  API -. LLM off .-> G[Gemini]
```

```mermaid
flowchart LR
  subgraph v2["V2 platform  [implemented, not deployed] — rc/v2-integration"]
    A2[FastAPI /api/v2<br/>TRACE_FEATURE_API_V2] -->|tenant_tx, RLS| PG[(PostgreSQL 16<br/>app role NOBYPASSRLS)]
    W1[worker --queue cpu] -->|SKIP LOCKED claim,<br/>lease + fencing token| PG
    W2[worker --queue io] --> PG
    A2 -->|SSE = short polling<br/>job_events seq| PG
    M[alembic<br/>migration role] -->|DDL, BYPASSRLS| PG
  end
  ID[IdentityPort:<br/>OIDC = 501 until TEN-02] -.-> A2
```

## 2. Four strategies

| Criterion | A. Fully managed multi-cloud | B. Managed API + DB, worker on a VM | C. One VM with Compose | **D. Keep Render v1; V2 on Render + Neon (combined container)** |
|---|---|---|---|---|
| Monthly cost | $0 only with a card on file and quotas watched; worker host not free | $0 with Oracle (card check, reclamation risk) | $0 with Oracle; else ≈ $5+ | **$0, no card** |
| Accounts to create | 5–6 | 3 | 1 | **1 new (Neon) + Render (exists)** |
| Security | many credentials, cross-provider traffic | VM hardening is on us | VM hardening, DB on the same host | **2 credentials (2 DB URLs), TLS to Neon, no VM** |
| Operations | highest | VM patching, backups | everything on us | **lowest** |
| Reliability | each free tier fails independently | VM reclaim when idle | single point, reclaim | **sleeps when idle; queue recovers on wake** |
| Cold start | several | API + DB | none (if not reclaimed) | **≈ 1 min Render + sub-second Neon** |
| Scales independently | yes | worker yes | no | **no (until workers move out, §6)** |
| Lock-in | spread | low | lowest | **low: plain Docker + plain PostgreSQL** |
| Migration path | — | to D or A | to B | **workers move out by changing one start command** |

**Selected: D**, because it is the only option that is $0 without a payment card, adds one account,
and keeps every durability guarantee of the job platform. More providers would add accounts,
credentials and failure points without adding capacity TRACE needs today.

## 3. Selected topology (Track B, [proposed], after TEN-02)

```mermaid
flowchart TB
  U[Users] -->|HTTPS| R1
  U -->|HTTPS| R2
  subgraph RW["Render workspace"]
    R1["trace-demo (Free) — main, v1  [running]<br/>SQLite, no LLM"]
    R2["trace-v2-staging (Free) — release candidate  [proposed]<br/>API + worker-cpu + worker-io in ONE container<br/>TRACE_ENV=production, no dev identity"]
  end
  R2 -->|TLS 5432, direct, app role| N[(Neon Free, Frankfurt, PG 16  [proposed]<br/>app data + job queue, RLS)]
  GH[GitHub Actions] -->|manual: preflight + alembic<br/>migration role| N
  R2 -->|OIDC code + PKCE, BFF cookie| IDP[Managed OIDC  [proposed, Aya 1]<br/>Zitadel Cloud or Auth0]
  R2 -.->|only if the team decides| GEM[Gemini API]
  R2 -.->|optional PLT-06| OBS[Grafana Cloud / Sentry  [deferred]]
```

| Component | Runs where | Talks to | Credentials |
|---|---|---|---|
| v1 demo | Render `trace-demo` | nothing | none |
| V2 API | Render staging container, process 1 | Neon (app role), IdP | `TRACE_DATABASE_URL` (secret), OIDC client secret (TEN-02) |
| Workers cpu/io | same container, processes 2–3 | Neon (app role) | `TRACE_DATABASE_URL` |
| Migrations | GitHub Actions `staging-db.yml` (manual) or a person's machine | Neon (migration role) | `TRACE_MIGRATION_DATABASE_URL` (GitHub environment secret only, never on Render) |
| Identity | managed OIDC (Aya 1 decides) | browser redirect, API back-channel | client id/secret |

Why the migration role never reaches Render: the running service needs only DML. Keeping the
BYPASSRLS role out of the runtime keeps a compromised API from bypassing tenant isolation.

## 4. Why workers live inside the API container (and when they move out)

* **No free worker host exists** without a card (providers.md). Render Free hosts web services only.
* **Jobs only arrive through the API.** While the container sleeps nobody can submit work. It
  sleeps after 15 minutes without requests, and analyses take 1–12 s (measured), so a job
  submitted before a sleep finishes long before it.
* **Guarantees unchanged.** Jobs are rows. A worker killed by a restart or spin-down loses its
  lease: `trace_requeue_expired()` puts the job back (or fails it after `max_attempts`), and the
  fencing token stops the old worker's late writes. Nothing is lost, nothing is double-applied.
* **Neon budget fits.** Workers poll only while the container is awake, so Neon's compute
  sleeps with it: 100 CU-h/month = 400 awake hours at 0.25 CU. With constant polling and
  separate hosting it would be 0.25 × 744 = 186 CU-h, and the database would be suspended
  mid-month. Set Neon's max autoscaling to 0.25 CU.
* **Memory fits.** API ≈ 60 MB, worker process ≈ 50–90 MB at demo/50-vehicle scale, 284 MB
  peak for a 250-vehicle analysis (measured, current-state.md). One cpu worker at a time
  stays under 512 MB. Larger networks need a bigger instance or an external worker.
* **Move out when:** the staging service must answer jobs without user traffic, networks
  exceed about 250 vehicles, or several analyses must run in parallel. Then the same image
  runs `python -m app.jobs.worker --queue cpu` on Railway Free (no card, stops when its $5
  credit is used), an Oracle A1 VM (card check, idle reclaim) or a paid Render worker ($7/mo).
  No code change is needed.

```mermaid
sequenceDiagram
  participant B as Browser
  participant A as API (staging)
  participant P as Neon
  participant W as worker-cpu (same container)
  B->>A: POST /api/v2/orgs/{org}/analyses (cookie, X-TRACE-CSRF)
  A->>P: INSERT incident, analysis, job (tenant_tx)
  A-->>B: 202 + job id
  B->>A: GET …/jobs/{id}/events (SSE, Last-Event-ID)
  loop every 0.5 s, short transactions
    A->>P: SELECT job_events WHERE seq > last
    A-->>B: event
  end
  W->>P: trace_claim_job() SKIP LOCKED → lease + fencing token
  W->>W: engine + search (deterministic)
  W->>P: result + SUCCEEDED (only if token still valid)
  Note over W,P: crash / spin-down → lease expires → requeued, attempt + 1
```

## 5. Networking and security

* **One origin.** API and SPA stay together. Splitting them (Vercel + Render, for example) would
  add CORS, cross-site cookies (`SameSite=None`), CSRF exposure and SSE across origins, for no gain.
* **Database traffic** goes over the public Internet with TLS. Neon requires TLS. Use
  `?sslmode=require` and verify the CA where the driver allows (`sslmode=verify-full` with the
  system CA bundle). There is no private network between Render and Neon. Choose **Frankfurt**
  for both (Render region at service creation, Neon `aws-eu-central-1`). Render Free has no
  static outbound IPs, so Neon IP allow-lists cannot be used; the credentials carry the security.
* **Two database roles.** The runtime uses `trace_app` (NOBYPASSRLS, owns nothing). The provider's
  owner role is the migration role and never reaches Render. `scripts/check_postgres_target.py`
  enforces both, including membership in bypassing roles such as `neon_superuser`.
* **Connections.** The API pool is 5 and each worker pool 2, all with `max_overflow=0`, so 9
  connections in total. Use Neon's **direct** endpoint (not `-pooler`) for workers and
  migrations. The pooled endpoint also works with TRACE's transaction-scoped locks and settings
  (it supports prepared statements). Never use Supabase's transaction port 6543: the preflight
  refuses it.
* **Exposure.** The public demo serves `/docs` and `/openapi.json` (v1 API description, no
  secrets). That is acceptable for the hackathon; turn it off for production. v2 and dev-login
  routes are absent from the public service (verified: 404).
* **Gemini.** Off on public services (EU/EEA term in providers.md). The key, if any, lives only
  in the backend's secret settings, never in the SPA build.

## 6. Failure analysis

| Event | Effect | Recovery | Verified |
|---|---|---|---|
| Render restarts or spins down the demo | v1 sessions and run history are lost (ephemeral SQLite) | new session on the next visit | documented by Render; Phase 0 marks interrupted runs failed at startup |
| Staging container restarts mid-job | running job keeps its lease until expiry | requeued by `trace_requeue_expired`, fencing rejects stale writes | platform tests (lease expiry, fencing) on PostgreSQL |
| Worker crash | same as above | same | platform tests |
| Neon cold start (scale to zero) | first query waits (Neon: "a few hundred milliseconds") | `pool_pre_ping` reconnects | pending: needs the Neon project |
| Neon CU-hours exhausted | database suspended until next month | staging down; v1 demo unaffected | provider doc |
| Network interruption to the DB | requests fail (500/503); workers retry claims on the next poll | automatic | pending live test |
| Duplicate execution | prevented: SKIP LOCKED + fencing token + unique idempotency keys | — | platform tests |
| SSE interruption | browser reconnects with `Last-Event-ID`; replay from `seq` | automatic | platform tests (resumable SSE) |
| Gemini 429 / quota | budget counts the call; run continues deterministic (`llm_degraded`) | automatic | AI tests (FakeLLM) |
| Render 750 h exhausted | **all** Free services in the workspace suspended, including the public demo | next month | provider doc. **Do not create the staging service in the demo's workspace before judging ends** |
| Redis / Kafka / monitoring down | not used | — | — |

## 7. Redis and Kafka (deferred, with their boundaries)

* **Redis**: none of today's needs requires it. Durable jobs live in PostgreSQL. The v1 demo is
  single-instance, so its rate limits and sessions stay in-process and in SQLite. The planned
  global LLM quota (AI-13) goes into PostgreSQL. Add Redis only for a measured hot path (for
  example caching deterministic evaluations by `state_hash` across several API instances), as a
  cache that may disappear.
* **Kafka**: the transactional `outbox` table is the event boundary. PLT-04's relay reads it, and
  a Kafka publisher would be one relay target among others. It becomes justified with external
  high-volume streams (telematics, carrier events) or several independent consumers, not before.

```mermaid
flowchart LR
  TX[(PostgreSQL tx:<br/>decision + audit + outbox row)] --> RELAY[PLT-04 relay  [deferred]]
  RELAY --> WH[webhooks / notifications]
  RELAY -.-> K[Kafka topic  [deferred]]
  K -.-> C1[analytics consumer]
  GPS[telematics  [future]] -.-> K
  API[API] -.->|cache by state_hash  [deferred]| RD[(Redis)]
```

## 8. Observability (staging, optional)

The API already exposes Prometheus metrics at `/metrics` when `TRACE_METRICS_ENABLED=true`, with
a closed label set (no tenant ids). The local compose `observability` profile scrapes them. For
staging, do **not** add a collector container to the 512 MB service. Either export OTLP directly
to Grafana Cloud Free (PLT-06; Grafana documents direct export for non-production) or add Sentry
Developer for errors only. Neither is required for the demo.
