# syntax=docker/dockerfile:1
# TRACE production image: Vite builds the SPA, FastAPI serves API + SPA on one origin.
# Secrets are never baked in: pass GEMINI_API_KEY etc. as runtime environment variables.
# Single worker by design (SQLite + in-process run state). Owner: Wassim (OPS-01).

# ---- 1. frontend build ------------------------------------------------------
FROM node:24-bookworm-slim AS web
WORKDIR /app/web
COPY web/package.json web/package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY web/ ./
RUN npm run build

# ---- 2. python runtime -------------------------------------------------------
FROM python:3.12-slim-bookworm AS runtime
COPY --from=ghcr.io/astral-sh/uv:0.11.2 /uv /usr/local/bin/uv
ENV UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    UV_PYTHON_DOWNLOADS=never \
    UV_PROJECT_ENVIRONMENT=/app/backend/.venv \
    PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1
WORKDIR /app/backend
COPY backend/pyproject.toml backend/uv.lock backend/.python-version ./
# Extra uv dependency groups. Empty (default) = the public demo image, unchanged. "platform" =
# the v2 staging image: PostgreSQL drivers, Alembic migrations and ops/staging/start.sh
# (TRACE_PROCESS_MODE=api|worker|combined|migrate, docs/infrastructure/staging-image.md).
ARG TRACE_UV_GROUPS=""
RUN uv sync --locked --no-dev --no-install-project \
    $(for g in ${TRACE_UV_GROUPS}; do printf ' --group %s' "$g"; done)
COPY backend/app ./app
# Real benchmark reports served by GET /api/benchmarks/latest (engine output only).
COPY bench/results /app/bench/results
COPY --from=web /app/web/dist /app/web/dist

# Staging files are copied only when the platform group is requested (bind mounts add nothing
# to the demo image's file system).
RUN --mount=type=bind,source=backend/migrations,target=/tmp/staging/migrations \
    --mount=type=bind,source=backend/alembic.ini,target=/tmp/staging/alembic.ini \
    --mount=type=bind,source=ops/staging,target=/tmp/staging/ops \
    case " ${TRACE_UV_GROUPS} " in *" platform "*) \
        cp -R /tmp/staging/migrations /tmp/staging/alembic.ini /app/backend/ \
        && mkdir -p /app/ops && cp -R /tmp/staging/ops /app/ops/staging \
        && rm -rf /app/backend/migrations/__pycache__ /app/ops/staging/__pycache__ ;; \
    esac \
 && useradd --create-home --uid 10001 trace \
 && mkdir -p /app/data && chown trace:trace /app/data
USER trace

ENV TRACE_ENV=production \
    PORT=8000 \
    PATH="/app/backend/.venv/bin:${PATH}"
EXPOSE 8000
# /app/data holds the SQLite sandbox DB; mount a volume if history must survive restarts.
CMD ["sh", "-c", "exec uvicorn app.main:app --host 0.0.0.0 --port ${PORT} --workers 1 --proxy-headers"]
