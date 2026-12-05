"""GET /api/health — implemented. Owner: Wassim (OPS-01).

GET /api/health/ready is an operational readiness probe for container platforms (staging
image, docs/infrastructure/staging-image.md). It is kept out of the OpenAPI contract
(include_in_schema=False) and does not change the /api/health response.
"""

from __future__ import annotations

import logging
from functools import lru_cache
from typing import Annotated, Any

from fastapi import APIRouter, Depends

from app.api.errors import TraceError
from app.api.schemas import HealthResponse
from app.config import APP_VERSION, PHASE, Settings, get_settings

router = APIRouter(tags=["health"])
log = logging.getLogger("trace.api")

READY_TIMEOUT_S = 3


@router.get("/health", response_model=HealthResponse, summary="Service health (no secrets)")
def health(settings: Annotated[Settings, Depends(get_settings)]) -> HealthResponse:
    return HealthResponse(
        status="ok",
        version=APP_VERSION,
        phase=PHASE,
        environment=settings.trace_env,
        llm_enabled=settings.llm_enabled,
        engine_ready=True,
        agents_ready=True,
    )


@lru_cache(maxsize=2)
def _probe_engine(url: str) -> Any:
    """Engine reserved for the probe. NullPool: every probe opens a fresh connection, so a
    dead pooled connection cannot hang it (a ping on a silently dropped TCP connection waits
    for the kernel's timeout); connect_timeout and statement_timeout bound the rest. Imported
    lazily: the demo image has no SQLAlchemy."""
    from sqlalchemy import create_engine
    from sqlalchemy.pool import NullPool

    timeout_ms = READY_TIMEOUT_S * 1000
    return create_engine(
        url,
        poolclass=NullPool,
        connect_args={
            "connect_timeout": READY_TIMEOUT_S,
            "options": f"-c statement_timeout={timeout_ms}",
        },
    )


@router.get("/health/ready", include_in_schema=False)
def ready(settings: Annotated[Settings, Depends(get_settings)]) -> dict[str, str]:
    """200 when this process can serve traffic. With API v2 and TRACE_DATABASE_URL set, the
    app role must reach PostgreSQL and the migrated schema (jobs table); otherwise 503
    NOT_READY. Without the platform database (the v1 demo) there is nothing to check."""
    if not settings.trace_feature_api_v2 or settings.trace_database_url is None:
        return {"status": "ready", "database": "not_configured"}
    try:
        from sqlalchemy import text

        engine = _probe_engine(settings.trace_database_url.get_secret_value())
        with engine.connect() as conn:
            conn.execute(text("SELECT 1 FROM jobs LIMIT 0"))
    except Exception as exc:  # never echo driver text: it can contain the host or user
        log.warning("readiness probe failed: %s", type(exc).__name__)
        raise TraceError(503, "NOT_READY", "The platform database is not reachable.") from None
    return {"status": "ready", "database": "ok"}
