"""World snapshot and dependency graph. Tickets SYS-02/SYS-05."""

from __future__ import annotations

from fastapi import APIRouter

from app.api.deps import COMMON_ERRORS, Service, SessionHeader
from app.domain.results import WorldGraph
from app.domain.world import World

router = APIRouter(tags=["world"])


@router.get(
    "/world",
    response_model=World,
    responses=COMMON_ERRORS,
    summary="Current session world snapshot (synthetic)",
)
def get_world(x_trace_session: SessionHeader, service: Service) -> World:
    service.require_session(x_trace_session)
    return service.world


@router.get(
    "/world/graph",
    response_model=WorldGraph,
    responses=COMMON_ERRORS,
    summary="Dependency graph: nodes and typed edges (all constraints per leg pair)",
)
def get_world_graph(x_trace_session: SessionHeader, service: Service) -> WorldGraph:
    service.require_session(x_trace_session)
    return service.graph
