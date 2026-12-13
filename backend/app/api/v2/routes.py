"""Builds the /api/v2 router from the catalog."""

from __future__ import annotations

import inspect
from typing import Annotated, Any

from fastapi import APIRouter, Body, Depends

from app.api.errors import ApiError, TraceError
from app.api.v2 import catalog
from app.api.v2.schemas import CapabilityState, EndpointStatus, V2Health
from app.config import Settings, get_settings

SettingsDep = Annotated[Settings, Depends(get_settings)]

ERROR_TEXT = {
    401: "Not authenticated (UNAUTHORIZED)",
    403: "Missing permission or outside site scope / approval limit (FORBIDDEN)",
    404: "Unknown or belongs to another organization (NOT_FOUND)",
    409: "Conflict, e.g. STALE_SNAPSHOT or idempotency mismatch (CONFLICT)",
    410: "Link expired (GONE)",
    412: "If-Match version mismatch (PRECONDITION_FAILED)",
    413: "Payload too large",
    415: "Unsupported media type",
    422: "Validation failed (VALIDATION_ERROR)",
    429: "Quota or rate limit (RATE_LIMITED)",
    501: "Planned, not implemented yet (NOT_IMPLEMENTED)",
    503: "Disabled in this deployment or provider unavailable (DISABLED / UNAVAILABLE)",
}


def health_view(settings: Settings) -> V2Health:
    return V2Health(
        enabled=settings.trace_feature_api_v2,
        endpoints=[
            EndpointStatus(
                method=e.method,
                path="/api/v2" + e.path,
                status=CapabilityState.IMPLEMENTED
                if e.status == catalog.IMPLEMENTED
                else CapabilityState.NOT_IMPLEMENTED,
                ticket=e.ticket,
                owner=e.owner,
            )
            for e in catalog.ENDPOINTS
        ],
    )


def _planned(endpoint: catalog.Endpoint):
    def handler(settings: SettingsDep, **_: Any) -> None:
        if not settings.trace_feature_api_v2:
            raise TraceError(503, "DISABLED", "API v2 is disabled in this deployment.")
        raise TraceError(
            501,
            "NOT_IMPLEMENTED",
            "This endpoint is part of the v2 contract but is not implemented yet.",
            {"ticket": endpoint.ticket, "owner": endpoint.owner},
        )

    params = [inspect.Parameter("settings", inspect.Parameter.KEYWORD_ONLY, annotation=SettingsDep)]
    params += [
        inspect.Parameter(name, inspect.Parameter.KEYWORD_ONLY, annotation=str)
        for name in endpoint.path_params
    ]
    if endpoint.request is not None:
        params.append(
            inspect.Parameter(
                "body",
                inspect.Parameter.KEYWORD_ONLY,
                default=Body(...),
                annotation=endpoint.request,
            )
        )
    handler.__signature__ = inspect.Signature(params)  # type: ignore[attr-defined]
    handler.__name__ = (
        (endpoint.method + "_" + endpoint.path).lower().translate(str.maketrans("/{}:-", "_____"))
    )
    return handler


def build_router() -> APIRouter:
    router = APIRouter(prefix="/v2")

    @router.get(
        "/health",
        response_model=V2Health,
        tags=["v2:platform"],
        summary="API v2 status and endpoint implementation matrix",
    )
    def v2_health(settings: SettingsDep) -> V2Health:
        return health_view(settings)

    from app.api.v2.ai_api import build_ai_router
    from app.api.v2.analyses_api import build_analyses_router
    from app.api.v2.decisions_api import build_decisions_router
    from app.api.v2.identity_api import build_identity_router
    from app.api.v2.imports_api import build_imports_router
    from app.api.v2.integrations_api import build_integrations_router
    from app.api.v2.jobs_api import build_jobs_router
    from app.api.v2.network_api import build_network_router
    from app.api.v2.notifications_api import build_notifications_router
    from app.api.v2.resilience_api import build_resilience_router

    router.include_router(build_jobs_router())
    router.include_router(build_analyses_router())
    router.include_router(build_decisions_router())
    router.include_router(build_identity_router())
    router.include_router(build_network_router())
    router.include_router(build_imports_router())
    router.include_router(build_notifications_router())
    router.include_router(build_integrations_router())
    router.include_router(build_resilience_router())
    router.include_router(build_ai_router())
    for endpoint in catalog.ENDPOINTS:
        if endpoint.status == catalog.IMPLEMENTED:
            continue
        codes = (*endpoint.errors, 501, 503)
        router.add_api_route(
            endpoint.path,
            _planned(endpoint),
            methods=[endpoint.method],
            response_model=endpoint.response,
            status_code=endpoint.success,
            summary=f"[PLANNED {endpoint.ticket}, {endpoint.owner}] {endpoint.summary}",
            description=(
                f"Permission: `{endpoint.permission or 'none (see preconditions)'}`. "
                f"Idempotency: {endpoint.idempotent or 'n/a'}. "
                f"Pagination: {'cursor' if endpoint.paginated else 'none'}. "
                f"Preconditions: {endpoint.preconditions or 'none'}. "
                f"Status: answers 501 NOT_IMPLEMENTED until {endpoint.ticket} lands."
            ),
            tags=[f"v2:{t}" for t in endpoint.tags],
            responses={
                c: {"model": ApiError, "description": ERROR_TEXT.get(c, "Error")} for c in codes
            },
        )
    return router
