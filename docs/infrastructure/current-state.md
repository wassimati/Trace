# Current state (verified 2026-12-05)

## Public deployment (PLT-07)

| Check | Result |
|---|---|
| URL | https://trace-demo-mf8k.onrender.com (Render Free, service `trace-demo`, branch `main`) |
| HTTPS | HTTP/2 via Render's edge (Cloudflare) to uvicorn; `http://` answers 301 to HTTPS |
| `/api/health` | 200 `{"status":"ok","environment":"production","llm_enabled":false,"engine_ready":true}` |
| Deployed version | the four entry assets (`index-DDDGi6eD.js`, `index-Bu6j88NG.css`, `react-BIcYmpqL.js`, `rolldown-runtime-Dl_DZoUm.js`) are **byte-identical** (sha256) to a local Docker build of `main` 800cf6a = `v0.2-stable`; `/api/benchmarks/latest` serves `20261204T231419Z`, the report that exists on `main` (develop has a newer one). The backend commit itself is shown only in the Render dashboard (human guide step 1) |
| `scripts/smoke.py … --spa` | **SMOKE OK**: health; session 201; world; run 202 → COMPLETED; scenarios `origin=ENGINE`; scenario detail; run events; another session reading the run → 404; benchmark 200; SPA fallback 200 |
| Values | No action **€3,300**, Greedy **€1,660**, recommended `P-SEARCH-c5a67b90f0` **€65**, all `origin: ENGINE`. They equal `docs/golden/demo_expected.json` (3,300 / 1,660 / 65) |
| Browser (installed Chrome, headless, 1440×900) | Handle an incident → Load demo incident → Analyse → workspace: trace steps, cascading graph, temporal replay, evidence (26); node inspector shows the causal path; Scenario Lab and proof card (€3,300 / €65 / €1,660, "saves €3,235 vs no action", synthetic assumptions listed); expert view; unknown run → "Run not found" card. **0 page errors, 0 failed API calls** in the main flow |
| Exposure | `/api/v2/*` and dev-login paths → 404 (the v1 image has no v2 routes); no secrets configured; `/docs` and `/openapi.json` are public (v1 API description, acceptable for the demo) |
| Latency (warm, from Europe, 30 requests) | `/api/health` p50 154 ms, p95 167 ms, max 192 ms |
| Analysis duration (warm) | submit → COMPLETED 0.97, 1.39, 1.42 s |
| Cold start | after 28.5 min without requests (last request 20:32:24Z): first `/api/health` answered 200 after **17.5 s**, the next one in 0.15 s (one measurement; Render documents up to about a minute) |
| Filesystem | ephemeral (Render docs): sessions and run history in SQLite are lost on restart, sleep and deploy. **Confirmed:** a session and run created at 20:25:31Z were readable at 20:32 (200) and gone after the idle period (`404 Unknown session` at 21:00:53Z) |

## Component inventory

| Component | Status | Notes |
|---|---|---|
| React + TypeScript + Vite SPA | implemented, required, **deployed** | served by FastAPI, same origin |
| FastAPI + uvicorn (1 process) | implemented, required, **deployed** | |
| Deterministic engine, recovery search, causal graph (NetworkX) | implemented, required, **deployed** | engine 1.0.0 on `main`; 1.1.0 on #14 (not released) |
| SQLite (v1 sessions/runs) | implemented, required for the demo, **deployed** (ephemeral) | |
| PostgreSQL 16 + SQLAlchemy + Alembic, RLS | implemented, **not integrated** in any deployment | develop: base; #7/#8/#11: repositories, analyses, decisions (in review) |
| PostgreSQL job queue + workers (cpu/io) | implemented (#7), not deployed | SKIP LOCKED, leases, fencing, retries |
| Resumable SSE (v2) | implemented (#7), not deployed | short polling; v1 has its own fetch-SSE (deployed) |
| Transactional outbox | implemented (rows written), relay not started (PLT-04) | |
| OIDC / identity | **not implemented** (TEN-02, Aya 1); v2 is fail-closed (401/501) | Keycloak not used |
| Gemini (`google-genai`) | implemented, optional; **off** in the deployment | EU term, providers.md |
| Prometheus `/metrics` | implemented, optional (`TRACE_METRICS_ENABLED`) | compose `observability` profile: Prometheus + Grafana locally |
| OpenTelemetry | planned (PLT-06) | |
| Docker (root image), Docker Compose profiles | implemented, deployed (root image) | `ops/platform.Dockerfile` for workers/migrations |
| GitHub Actions CI (4 jobs) | implemented | no deployment job; Render pulls `main` |
| Redis, Kafka | **not in the repository**; deferred | architecture.md §7 |
| Reverse proxy | not needed | Render's edge terminates TLS |
| Object storage, CDN, email, notifications | not needed | |
| Error tracking (Sentry) | not implemented, optional | |
| Database backups | not applicable to the demo; Neon restore window for staging | |

## Measured resources

See [release-and-operations.md](release-and-operations.md#capacity-measured-on-2026-12-05-intel-mac-not-production-claims).
In short: the demo image idles at 53 MiB and peaks at 69 MiB with five parallel analyses. The
API process imports in 60 MB RSS. A 250-vehicle analysis needs 284 MB and 12 s in one process.
