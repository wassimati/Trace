# Deployment

Owner: Wassim (OPS-01, PLT-07). Status: **public demo deployed on Render Free and verified on
2026-12-05**: https://trace-demo-mf8k.onrender.com (branch `main`, v0.2-stable). Infrastructure
plans for V2: [infrastructure/](infrastructure/README.md).

## Local development

```bash
make setup      # uv sync (backend) + npm ci (web)
make dev        # FastAPI :8000 + Vite :5173 (proxies /api); Ctrl+C stops both
make smoke      # checks a running backend; make smoke URL=http://localhost:5173 via proxy
```

Manual equivalents and Windows notes are in `CONTRIBUTING.md`.

## Configuration

The backend always reads the **repository-root `.env`** (copy `.env.example`); real
environment variables override it. Key variables:

| Variable | Default | Notes |
|---|---|---|
| `TRACE_ENV` | `development` | `production` in the image |
| `TRACE_LLM_ENABLED` | `false` | LLM used only if this, a key and a model are set |
| `GEMINI_API_KEY` | empty | Server secret; never committed, logged or sent to browsers |
| `GEMINI_MODEL` | empty | Set after the AI-01 spike |
| `TRACE_MAX_LLM_CALLS` | `4` | Per run |
| `TRACE_DAILY_LLM_CALL_LIMIT` | `0` | From measured free-tier quota |
| `TRACE_MAX_SIMULATIONS` | `100` | Bounded search |
| `TRACE_LLM_TIMEOUT_SECONDS` | `30` | |
| `TRACE_DB_PATH` | `./data/trace.sqlite3` | Relative to repo root (`/app/data` in Docker) |
| `TRACE_STATIC_DIR` | empty | Auto-detects `web/dist` |
| `PORT` | `8000` | Container listen port |

## Docker

Multi-stage `Dockerfile`:

1. `node:24-bookworm-slim` — `npm ci` + `npm run build` → `web/dist`.
2. `python:3.12-slim-bookworm` + uv 0.11.2 — `uv sync --locked --no-dev`; copies
   `backend/app` and the built SPA; runs as non-root user `trace` (uid 10001).
3. `uvicorn app.main:app --host 0.0.0.0 --port $PORT --workers 1 --proxy-headers`.

```bash
make docker-build                      # docker build -t trace:dev .
make docker-run                        # serves http://localhost:8000
docker run --rm -p 8000:8000 -e TRACE_LLM_ENABLED=true -e GEMINI_API_KEY=... -e GEMINI_MODEL=... trace:dev
```

- No secrets in the image; pass them at runtime via the host's secret settings.
- **Single worker** by design: SQLite and in-process run state. Scale up, not out.
- SQLite lives in `/app/data` (sandbox sessions and run history only; seed data ships in
  the image). Without a volume, history resets on restart — acceptable for the sandbox.
- Same-origin: FastAPI serves `/api/*` and the SPA; no CORS.
- Startup takes a few seconds; `scripts/smoke.py` waits up to 20 s for `/api/health`.

**Verified locally on 2026-12-03** (Intel Mac, macOS 13.7, Docker 28.5.1): image builds
(~510 MB); `python3 scripts/smoke.py http://localhost:8001 --spa` against the container →
`/api/health` 200 (`environment: production`), planned endpoint 501, SPA deep-link fallback 200,
hashed assets 200; process runs as uid 10001. Not yet verified on any hosting provider.

## CI (GitHub Actions)

`.github/workflows/ci.yml` runs on every push and pull request; no API key required.

| Job | Steps |
|---|---|
| Backend | uv 0.11.2 → `uv sync --locked` → `ruff check` → `ruff format --check` → `pytest` |
| Frontend | Node 24 → `npm ci` → ESLint → `tsc -b` → Vitest → `vite build` |
| Contracts | `make contracts-check` (OpenAPI, fixtures, TS types in sync) |

No automatic deployment is configured.

## Hosting: Render Free (decided 2026-12-05)

| Setting | Value |
|---|---|
| Service | `trace-demo`, Web Service, Docker (root `Dockerfile`), instance type **Free** (0.1 CPU, 512 MB) |
| Branch | `main` (only verified releases). Turn **Auto-Deploy off** and deploy by hand after a release |
| Environment | `TRACE_ENV=production`, `TRACE_LLM_ENABLED=false`; nothing else; no secrets |
| Health check | `/api/health` |

Behaviour of the free instance (Render docs, https://render.com/docs/free): it sleeps after 15
minutes without inbound traffic and needs about a minute to wake; the filesystem is ephemeral
(SQLite sessions and run history are lost on restart, sleep or deploy; the seed world ships in
the image); the workspace has 750 free instance-hours a month, after which all its free services
are suspended until the next month. Do not add an automatic pinger.

Measured cold start: 17.5 s after 28 idle minutes; a run created before the idle period
returned 404 afterwards (ephemeral). Verification on 2026-12-05 (evidence in [infrastructure/current-state.md](infrastructure/current-state.md)):
`scripts/smoke.py … --spa` SMOKE OK; browser walkthrough (installed Chrome, headless) with
No action €3,300 / Greedy €1,660 / recommended €65, all `origin: ENGINE`, equal to
`docs/golden/demo_expected.json`; served frontend files byte-identical to a build of 800cf6a;
no `/api/v2` or dev-login routes reachable.

Rollback: Render → Events → previous deploy → Rollback (or deploy commit 800cf6a).

## Deployment checklist

- [x] Image builds from a clean clone; dependencies pinned by lockfiles (Render build + local build of 800cf6a)
- [x] `GET /api/health` returns `ok` on the public URL
- [x] A deterministic incident run completes on the public URL (smoke + browser, 2026-12-05)
- [ ] Hybrid run works or degrades visibly (`LLM_DEGRADED`) when quota is exhausted (n/a: LLM off on the public demo, see infrastructure/providers.md for the Gemini EU terms)
- [x] Secrets set only in the host's secret store; nothing in logs (the demo has no secrets)
- [x] Per-session random token, rate caps, single worker (cross-session read → 404 on the public URL)
- [ ] Private-window test of every submitted link (demo URL done in a fresh headless Chrome profile; repeat with the video link before submission)
