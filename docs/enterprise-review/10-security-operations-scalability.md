# 10 — Part IX: security, tenant isolation, observability, infrastructure, CI/CD, performance

Tenant isolation design is in 04 §4; this file does not repeat it.

## 1. Threat model (STRIDE, condensed)

| Threat | Example in TRACE | Control |
|---|---|---|
| Spoofing | stolen session cookie; forged connector webhook | OIDC + HTTP-only Secure SameSite cookies; MFA for owners/approvers; HMAC-signed webhooks per tenant |
| Tampering | editing a decision after approval | append-only audit + hash chain; DB role without UPDATE/DELETE on audit |
| Repudiation | "I never approved that" | decision records with actor, snapshot hash, plan hash, timestamp |
| Information disclosure | cross-tenant read via id guessing; driver location leaks | RLS + `(tenant_id,id)` lookups + 404; field-level permission for costs; position retention limits |
| Denial of service | flooding runs/scans; burning the shared LLM quota | per-tenant and global quotas; job concurrency caps; bounded search budgets (exist) |
| Elevation of privilege | dispatcher approving above limit; platform admin reading tenant data | permission checks in one dependency; break-glass support access, audited |
| **LLM-specific** | prompt injection in incident text / imported notes; model asking for unknown entities; data exfiltration via the model | LLM can only output typed actions (exists); tools are read-only closures bound to one tenant snapshot; no URL fetching; outputs validated and simulated; free-text never used as an instruction channel; minimal context (no other tenants, no secrets) |

## 2. Security controls checklist (proposed v1 product)

- Secrets: never in images or repo (true today); runtime env / platform secret store;
  per-tenant connector credentials encrypted at rest (envelope encryption, KMS when hosted).
- Transport: TLS everywhere; HSTS; strict CSP for the SPA (no inline scripts).
- Input: Pydantic validation at every boundary (exists); upload limits (size, rows, MIME);
  CSV formula injection neutralised on export.
- Dependencies: lockfiles (exist), Dependabot/Renovate, `pip-audit` + `npm audit` in CI,
  container image scan (Trivy).
- Data protection (GDPR): DPIA for driver tracking (WP29 Opinion 2/2017; ICO 2023 monitoring
  guidance): purpose limitation, no off-duty tracking, retention limits, tenant DPA, data export
  and deletion per tenant.
- LLM data: free-tier Gemini inputs may be used by Google and reviewed by humans and the free
  tier is not for services offered to EEA/UK/CH users (sources/logistics.md) → **real customer
  data requires a paid, data-protected tier or no LLM**. This is a hard product constraint, not
  a detail.

## 3. Observability

| Signal | Tooling | What to measure |
|---|---|---|
| Logs | structured JSON (stdlib logging + context vars: tenant, run, job, request id) | never log incident free text or credentials at INFO |
| Metrics | Prometheus client → Grafana (or the host's built-in metrics first) | run duration, evaluations/run, search budget exhaustion rate, queue depth/age, LLM calls/tokens/errors by tenant, 4xx/5xx, snapshot compile time |
| Traces | OpenTelemetry SDK (FastAPI + DB instrumentation) | API → job → engine spans; useful once there are workers |
| Product signals | decisions: recommended vs chosen, override reasons; predicted vs actual (outcome loop) | the metrics that prove value to a customer |

Start with logs + a `/metrics` endpoint; add OpenTelemetry when the worker split exists.
Grafana/Prometheus stack is optional for a hosted SaaS that offers built-in metrics.

## 4. Infrastructure & deployment

| Stage | Shape |
|---|---|
| Hackathon / demo | 1 container (exists), SQLite, free host (Render free: sleeps after 15 min idle, no persistent disk → seed on startup; backup: Railway free) |
| Pilot (1–5 tenants) | Docker Compose or a PaaS: `api`, `worker`, `postgres`, `redis`; daily logical backups; one region in the EU |
| SaaS | Managed Postgres (PITR backups), managed Redis, 2+ API instances, N workers autoscaled on queue depth, object storage for imports/snapshots, CDN for the SPA |
| Enterprise option | Same image deployed in a customer VPC (silo) |

Kubernetes is not justified until there are several services with independent scaling and an
operator to run it; a PaaS or Compose covers the pilot and early SaaS stages.

## 5. CI/CD

Today: GitHub Actions with ruff, pytest, eslint, tsc, vitest, build, contracts check (good).
Known issues: unresolved `setup-uv@v10` pin (02, A10); Linux-flaky frontend tests (02, A9);
e2e not in CI.

Target pipeline: lint/type/test (parallel) → contracts check → build image once (tag = git SHA)
→ Trivy scan → e2e against the built image (Playwright, API mode, deterministic) →
deploy to staging on `main` → manual promotion to production → post-deploy smoke
(`scripts/smoke.py` exists). DB migrations with Alembic, expand/contract style, run as a
pre-deploy job. **Jenkins: rejected** — GitHub Actions already covers this with less ops.

## 6. Performance & scalability strategy

1. **Measure first**: a reproducible load test (k6 or Locust) with three scenarios — 50
   concurrent users browsing, 20 concurrent runs, one N-1 scan — on a synthetic world sized
   like a real customer (e.g. 150 vehicles, 1,500 legs). Today's numbers exist only for the
   13-node demo world.
2. **Engine hot path**: profile `_schedule` on the large synthetic world before optimising;
   incremental re-simulation (only legs downstream of the change) is the likely 10× win if
   needed — but it duplicates logic, so require a property test that incremental == full.
3. **Parallelism**: scenario evaluations are independent → `ProcessPoolExecutor` inside a
   worker, then more workers. Python GIL is not a problem for process-level parallelism.
4. **Caching**: memoise `evaluate(snapshot_hash, plan_hash)` (pure function) in Redis/Postgres —
   N-1 scans and robust grids re-evaluate many identical plans.
5. **DB**: status columns + indexes (A2), time-partitioned telemetry, retention jobs.
