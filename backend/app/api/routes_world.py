"""World and dependency graph. Status: PLANNED (SYS-04/SYS-05, Wassim)."""

from __future__ import annotations

from fastapi import APIRouter

from app.api.deps import COMMON_ERRORS, PLANNED, SessionHeader
from app.api.errors import not_implemented
from app.domain.results import WorldGraph
from app.domain.world import World

router = APIRouter(tags=["world"])


@router.get(
    "/world",
    response_model=World,
    responses={**PLANNED, **COMMON_ERRORS},
    summary="PLANNED: current session world snapshot",
)
def get_world(x_trace_session: SessionHeader) -> World:
    raise not_implemented("SYS-05", "wassim")


@router.get(
    "/world/graph",
    response_model=WorldGraph,
    responses={**PLANNED, **COMMON_ERRORS},
    summary="PLANNED: dependency graph nodes and typed edges",
)
def get_world_graph(x_trace_session: SessionHeader) -> WorldGraph:
    raise not_implemented("SYS-04", "wassim")
