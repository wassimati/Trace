# Release, operations, cost and capacity

## Pipeline

```mermaid
flowchart LR
  PR[PR into develop] --> CI[CI: ruff, pytest, eslint, tsc, vitest,<br/>build, contracts drift, PostgreSQL suite]
  CI --> REV[named reviewer approves]
  REV --> DEV[develop]
  DEV --> RC[release candidate branch<br/>make check + platform suite + Docker smoke + browser walkthrough]
  RC --> REL[release PR develop → main<br/>reviewed]
  REL --> TAG[tag vX.Y on main]
  TAG --> DEP[manual deploy on Render<br/>auto-deploy off]
  DEP --> SMOKE[scripts/smoke.py URL --spa<br/>+ browser walkthrough]
  SMOKE -->|fail| RB[rollback: redeploy previous deploy]
  MIG[staging-db.yml: preflight → alembic → preflight] -.->|V2 only, manual| DB[(staging DB)]
```

* **Build / test / contracts:** `.github/workflows/ci.yml` (unchanged) on every push and PR. It
  includes the PostgreSQL job, which now also runs the preflight tests.
* **Migration verification:** CI runs every migration on a fresh PostgreSQL in the platform job.
  For a real staging database, `staging-db.yml` (manual, `staging` environment).
* **Deploy:** Render deploys from `main`. Turn auto-deploy off (human guide step 1), so
  that only a deliberate "Manual Deploy → Deploy latest commit" after a release publishes anything.
  No Jenkins, Terraform or Kubernetes: one service and one manual promotion do not need them.
* **Rollback:** Render → trace-demo → Events → pick the previous successful deploy →
  "Rollback". Or redeploy the commit of the last tag (`v0.2-stable` = 800cf6a). The SQLite data
  is ephemeral, so no data rollback is needed. For V2, migrations are forward-only. Back up first:
  on Neon, use the restore window (6 h on Free) or `pg_dump` with the migration URL.

## Cost inventory (selected design)

| Service | Plan | Fixed cost | Included | Limit behaviour | Card | Upgrade trigger |
|---|---|---|---|---|---|---|
| Render `trace-demo` | Free web | $0 | 512 MB, 0.1 CPU, 750 h/workspace/month | Free services suspended until next month | no | judges see cold starts often, or the shared hours run out |
| Render staging (future) | Free web | $0 | same, shares the 750 h if in the same workspace | same | no | worker must run without traffic → move the worker out |
| Neon (future) | Free | $0 | 1 GB, 100 CU-h, 0.25–2 CU | compute suspended | no | > 400 awake hours/month or > 1 GB |
| GitHub Actions | free for this repo's plan (private repos have a monthly minutes quota; *unverified* for this account) | $0 | — | jobs stop | — | CI minutes exhausted |
| Gemini | not used in deployed services | $0 | — | 429 | — | team decision |
| **Total** | | **$0/month** | | | | |

Paid scenarios (planning only, prices from the providers' pages on 2026-12-05; nothing to buy
without a team decision):

| Budget | What it buys |
|---|---|
| $0 | the selected design; staging sleeps; workers inside the API container |
| $5–10 | Railway Hobby or Fly.io with a card for an always-on worker (a 256 MB Fly Machine ≈ $2.19/mo), **or** a Render Background Worker ($7) |
| $10–20 | Render paid instance for the API (no sleep) + a Render worker; Neon stays free |
| $20–50 | above + a paid PostgreSQL tier with backups/PITR (for example Supabase Pro, or Neon usage-based) + Sentry/Grafana within free quotas |

## Capacity (measured on 2026-12-05, Intel Mac; not production claims)

| Workload | Measured | Where |
|---|---|---|
| Public demo `/api/health` | p50 154 ms, p95 167 ms (30 requests, warm, from Europe) | Render |
| Public demo analysis, submit → completed | 0.97–1.42 s (3 runs, warm) | Render |
| Stable image idle / peak memory (5 concurrent analyses) | 53 MiB / 69 MiB | Docker `--cpus 0.1 --memory 512m` |
| Same, analysis duration at a strict 0.1 CPU | 2.3–3.4 s alone; 11–19 s with 5 in parallel | Docker |
| Same, container start to healthy at 0.1 CPU | 47.6 s | Docker |
| One analysis, demo network (5 vehicles), 102 evaluations | 0.15 s, 49 MB peak RSS | in-process |
| 50 vehicles (generated) | 0.97 s, 9.5 ms/evaluation, 92 MB | in-process |
| 250 vehicles (generated) | 11.8 s, 115 ms/evaluation, 284 MB | in-process |
| V2 analysis through PostgreSQL + worker (demo) | 1.6 s submit → SUCCEEDED; 102 evaluations | local compose (rc/v2-integration) |

Render's 0.1 CPU behaved better than Docker's strict quota (1–1.4 s against 2.3–3.4 s), probably
because Render allows bursts; this is *unverified*. Evaluation cost grows faster than linearly
with network size (1.5 → 9.5 → 115 ms). 2,500 vehicles was not measured; that is ENG-03.

## Scaling path

| Stage | Bottleneck first hit | Change |
|---|---|---|
| 1 demo user | cold start | warm up before judging |
| 10 concurrent users (v1 demo) | 0.1 CPU: parallel analyses queue (5 in parallel ≈ 19 s at strict 0.1 CPU) | paid instance (more CPU) |
| 50-vehicle tenants (V2) | none at demo scale | — |
| 250-vehicle tenants | worker memory (284 MB per analysis) and time (12 s) | separate worker with ≥ 1 GB; `TRACE_ANALYSIS_MAX_SIMULATIONS` stays bounded |
| several organisations | Neon CU-hours (awake time), API connections (9 per container) | paid Neon tier; pooled endpoint for the API |
| 2,500 vehicles | engine time per evaluation (unmeasured) | ENG-03 measurements first; then dedicated worker pool, caching by `state_hash` (Redis justified only then) |
| external event streams | outbox throughput | PLT-04 relay, then Kafka if consumers multiply |
| live AI at scale | free-tier quota and EU terms | paid tier only after a team decision |

## Operations checklist

* Before judging: open `/api/health`, run `python3 scripts/smoke.py https://trace-demo-mf8k.onrender.com --spa`.
* After any deploy: the same smoke test plus the browser walkthrough (load the demo incident → €65).
* Logs: Render → trace-demo → Logs. No external log shipping on Free.
* Secret scan before each PR: `git diff --cached | grep -nE "postgres(ql)?(\+psycopg)?://[^:@/]+:[^@]+@|AIza|sk-"` must print nothing.
