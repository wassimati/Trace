"""Sandbox sessions. Status: PLANNED (SYS-05, Wassim) — returns 501 until implemented.

Strategy: POST /api/sessions returns a random token. Clients send it as X-Trace-Session.
Every run, event stream, scenario and reset must verify the session owns the resource.
"""

from __future__ import annotations

from fastapi import APIRouter

from app.api.deps import COMMON_ERRORS, PLANNED, SessionHeader
from app.api.errors import not_implemented
from app.api.schemas import SessionCreated, SessionReset

router = APIRouter(tags=["sessions"])


@router.post(
    "/sessions",
    response_model=SessionCreated,
    status_code=201,
    responses=PLANNED,
    summary="PLANNED: create an isolated sandbox session with the seed world",
)
def create_session() -> SessionCreated:
    raise not_implemented("SYS-05", "wassim")


@router.post(
    "/sessions/{session_id}/reset",
    response_model=SessionReset,
    responses={**PLANNED, **COMMON_ERRORS},
    summary="PLANNED: reset only this session's sandbox",
)
def reset_session(session_id: str, x_trace_session: SessionHeader) -> SessionReset:
    raise not_implemented("SYS-05", "wassim")
