# Platform image for migrations and workers (compose profile "platform"). The demo image is
# the root Dockerfile and does not include the platform dependency group.
FROM python:3.12-slim-bookworm
COPY --from=ghcr.io/astral-sh/uv:0.11.2 /uv /usr/local/bin/uv
WORKDIR /app
ENV UV_LINK_MODE=copy UV_PYTHON_DOWNLOADS=never
COPY backend/pyproject.toml backend/uv.lock ./
# TRACE_OTEL=true adds the optional OpenTelemetry SDK (PLT-06); tracing still needs
# TRACE_OTEL_ENABLED=true at run time.
ARG TRACE_OTEL=false
RUN uv sync --locked --no-dev --group platform \
    $( [ "$TRACE_OTEL" = "true" ] && echo --group otel ) --no-install-project
COPY backend/app ./app
COPY backend/migrations ./migrations
COPY backend/alembic.ini ./alembic.ini
RUN useradd --uid 10001 --no-create-home trace
ENV PATH=/app/.venv/bin:$PATH PYTHONDONTWRITEBYTECODE=1
USER trace
