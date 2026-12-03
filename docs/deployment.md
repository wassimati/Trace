# Deployment

Owner: Wassim (OPS-01). Status: Docker image and CI defined; **no hosting chosen yet.**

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

## Hosting (undecided)

Evaluate a legitimate free host that supports a Docker/Python web service. Before relying
on it, verify: cold-start time, SSE/streaming support and timeouts, persistence behaviour,
memory limits, and HTTPS URL. If no free option is suitable, the team decides together
whether to pay for hosting — nothing is purchased without that decision. Gemini stays
free-tier only regardless.

## Deployment checklist

- [ ] Image builds from a clean clone; dependencies pinned by lockfiles
- [ ] `GET /api/health` returns `ok` on the public URL
- [ ] A deterministic incident run completes on the public URL (once SYS-05/AI-05 exist)
- [ ] Hybrid run works or degrades visibly (`LLM_DEGRADED`) when quota is exhausted
- [ ] Secrets set only in the host's secret store; nothing in logs
- [ ] Per-session random token, rate caps, single worker
- [ ] Private-window test of every submitted link
