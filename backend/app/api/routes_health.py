"""GET /api/health — implemented. Owner: Wassim (OPS-01)."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends

from app.api.schemas import HealthResponse
from app.config import APP_VERSION, PHASE, Settings, get_settings

router = APIRouter(tags=["health"])


@router.get("/health", response_model=HealthResponse, summary="Service health (no secrets)")
def health(settings: Annotated[Settings, Depends(get_settings)]) -> HealthResponse:
    return HealthResponse(
        status="ok",
        version=APP_VERSION,
        phase=PHASE,
        environment=settings.trace_env,
        llm_enabled=settings.llm_enabled,
        engine_ready=False,
        agents_ready=False,
    )
