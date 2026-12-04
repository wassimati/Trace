"""Sandbox sessions. Ticket SYS-05.

POST /api/sessions returns a random token. Clients send it as X-Trace-Session. Every run,
event stream, scenario and reset verifies that the session owns the resource (else 404).
"""

from __future__ import annotations

from fastapi import APIRouter

from app.api.deps import COMMON_ERRORS, Service, SessionHeader
from app.api.schemas import SessionCreated, SessionReset

router = APIRouter(tags=["sessions"])


@router.post(
    "/sessions",
    response_model=SessionCreated,
    status_code=201,
    summary="Create an isolated sandbox session with the seed world",
)
def create_session(service: Service) -> SessionCreated:
    return SessionCreated(
        session_id=service.create_session(),
        world_id=service.world.world_id,
        world_version=service.world.version,
    )


@router.post(
    "/sessions/{session_id}/reset",
    response_model=SessionReset,
    responses=COMMON_ERRORS,
    summary="Reset only this session's sandbox (cancels and removes its runs)",
)
async def reset_session(
    session_id: str, x_trace_session: SessionHeader, service: Service
) -> SessionReset:
    await service.reset_session(x_trace_session, session_id)
    return SessionReset(session_id=session_id, world_version=service.world.version)
