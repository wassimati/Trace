"""Shared FastAPI dependencies. Owner: Wassim (SYS-05)."""

from __future__ import annotations

from typing import Annotated

from fastapi import Header

from app.api.errors import ApiError
from app.api.schemas import SESSION_HEADER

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
