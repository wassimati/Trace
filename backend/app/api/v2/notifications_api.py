"""Public driver acknowledgement (TEN-08, Aya 1).

POST /acknowledgements/{token}: no login. 200 the first time and every time after (the first
time is kept), 404 for a link TRACE never issued, 410 once it has expired.
"""

from __future__ import annotations

from typing import Annotated, Any

from fastapi import APIRouter, Depends

from app.api.v2.context import platform_engine
from app.api.v2.jobs_api import _endpoint, _route_args
from app.api.v2.schemas import Acknowledgement


def build_notifications_router() -> APIRouter:
    router = APIRouter()
    ack = _endpoint("POST", "/acknowledgements/{token}")
    args = _route_args(ack, "No login. Pressing again returns the first time.")
    args["description"] = args.get("description", "").replace(
        "Permission: `None`", "Permission: none (public link)"
    )

    @router.post(ack.path, **args)
    def acknowledge(
        token: str, engine: Annotated[Any, Depends(platform_engine)]
    ) -> Acknowledgement:
        from app.notifications.links import AcknowledgementStore

        return AcknowledgementStore(engine).acknowledge(token)

    return router
