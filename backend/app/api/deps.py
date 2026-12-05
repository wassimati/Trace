"""Shared FastAPI dependencies. Owner: Wassim (SYS-05)."""

from __future__ import annotations

from typing import Annotated

from fastapi import Depends, Header, Request

from app.api.errors import ApiError
from app.api.schemas import SESSION_HEADER
from app.api.service import TraceService
from app.config import Settings, get_settings

SessionHeader = Annotated[
    str,
    Header(
        alias=SESSION_HEADER,
        min_length=16,
        max_length=128,
        description="Sandbox session token from POST /api/sessions.",
    ),
]

PLANNED = {501: {"model": ApiError, "description": "Planned endpoint, not implemented yet"}}
COMMON_ERRORS = {
    404: {"model": ApiError, "description": "Unknown or foreign resource"},
    422: {"model": ApiError, "description": "Validation error"},
}


def get_service(
    request: Request, settings: Annotated[Settings, Depends(get_settings)]
) -> TraceService:
    """One TraceService per app and database path (tests override settings per case)."""
    services: dict = request.app.state.__dict__.setdefault("trace_services", {})
    key = str(settings.db_path)
    if key not in services:
        registry = getattr(request.app.state, "metrics", None)
        services[key] = TraceService(
            settings, observe_run=registry.demo_run if registry is not None else None
        )
    return services[key]


Service = Annotated[TraceService, Depends(get_service)]
