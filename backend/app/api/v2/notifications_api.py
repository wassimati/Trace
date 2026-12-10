"""Driver acknowledgement links (TEN-08, Aya 1; contract D-77, security requirements D-78).

* `POST /acknowledgements` (public, no login): the token is in the JSON body, never in the
  URL path. 200 the first time and every time after (the first time is kept), 404 for a link
  TRACE never issued, 410 once expired or revoked, 429 above the per-client rate limit.
* `POST/GET/DELETE /orgs/{org}/decisions/{decision_id}/acknowledgement-links`: issue (tokens
  shown once, `Cache-Control: no-store`), list without tokens, revoke.
"""

from __future__ import annotations

from typing import Annotated, Any
from uuid import UUID

from fastapi import APIRouter, Depends, Request, Response

from app.api.ratelimit import SlidingWindow
from app.api.v2 import catalog
from app.api.v2.context import RequestContext, platform_engine, requires
from app.api.v2.jobs_api import _endpoint, _route_args
from app.api.v2.schemas import (
    Acknowledgement,
    AcknowledgementLinks,
    AcknowledgementLinkStatus,
    AcknowledgeRequest,
    CreateAcknowledgementLinks,
    IssuedAcknowledgementLink,
)
from app.platform.errors import NotFound, TraceDomainError

# Per client (IP address as seen by this process), per process: a driver presses once or
# twice; this stops token guessing and floods. Tokens have 256 random bits, so the limit is
# defence in depth, not the main protection.
ACK_RATE_PER_MINUTE = 20


class AckRateLimited(TraceDomainError):
    status, code = 429, "RATE_LIMITED"


def _uuid(value: str, what: str) -> UUID:
    try:
        return UUID(value)
    except ValueError:
        raise NotFound(f"{what} not found") from None


def build_notifications_router() -> APIRouter:
    router = APIRouter()
    org = catalog.ORG
    limiter = SlidingWindow(ACK_RATE_PER_MINUTE, window_s=60.0)

    ack = _endpoint("POST", "/acknowledgements")
    args = _route_args(
        ack,
        "No login. The token goes in the body (never in the URL path). Pressing again "
        "returns the first time. Acknowledgement = receipt confirmed, not proof of execution.",
    )
    args["description"] = args.get("description", "").replace(
        "Permission: `None`", "Permission: none (public link)"
    )

    @router.post(ack.path, **args)
    def acknowledge(
        body: AcknowledgeRequest,
        request: Request,
        response: Response,
        engine: Annotated[Any, Depends(platform_engine)],
    ) -> Acknowledgement:
        from app.notifications.links import AcknowledgementStore

        client = request.client.host if request.client else "unknown"
        if not limiter.allow(client):
            raise AckRateLimited("too many attempts: wait a minute and try again")
        response.headers["Cache-Control"] = "no-store"
        return AcknowledgementStore(engine).acknowledge(body.token)

    links_path = org + "/decisions/{decision_id}/acknowledgement-links"
    issue = _endpoint("POST", links_path)

    @router.post(
        issue.path,
        **_route_args(
            issue,
            "Tokens are in this response only (Cache-Control: no-store); TRACE keeps their "
            "SHA-256. Requires the X-TRACE-CSRF: 1 header.",
        ),
    )
    def issue_links(
        decision_id: str,
        body: CreateAcknowledgementLinks,
        response: Response,
        ctx: Annotated[RequestContext, Depends(requires("decision:approve"))],
    ) -> AcknowledgementLinks:
        from app.notifications.links import AcknowledgementStore

        decision = _uuid(decision_id, "decision")
        links = AcknowledgementStore(ctx.engine).issue(
            ctx.tenant_id,
            decision,
            list(body.driver_ids),
            actor=ctx.tenant.user_id,
            hours=body.hours,
        )
        response.headers["Cache-Control"] = "no-store"
        return AcknowledgementLinks(
            decision_id=decision,
            links=[
                IssuedAcknowledgementLink(
                    link_id=link.link_id,
                    driver_id=link.driver_id,
                    token=link.token,
                    expires_at=link.expires_at,
                )
                for link in links
            ],
        )

    listing = _endpoint("GET", links_path)

    @router.get(listing.path, **_route_args(listing, "Never returns tokens."))
    def list_links(
        decision_id: str,
        ctx: Annotated[RequestContext, Depends(requires("decision:read"))],
    ) -> list[AcknowledgementLinkStatus]:
        from app.notifications.links import AcknowledgementStore

        rows = AcknowledgementStore(ctx.engine).status(
            ctx.tenant_id, _uuid(decision_id, "decision")
        )
        return [
            AcknowledgementLinkStatus(
                link_id=r.link_id,
                driver_id=r.driver_id,
                state=r.state,
                created_at=r.created_at,
                expires_at=r.expires_at,
                acknowledged_at=r.acknowledged_at,
                revoked_at=r.revoked_at,
            )
            for r in rows
        ]

    revoke = _endpoint("DELETE", links_path + "/{link_id}")

    @router.delete(
        revoke.path,
        **_route_args(revoke, "Requires the X-TRACE-CSRF: 1 header."),
        response_class=Response,
    )
    def revoke_link(
        decision_id: str,
        link_id: str,
        ctx: Annotated[RequestContext, Depends(requires("decision:approve"))],
    ) -> Response:
        from app.notifications.links import AcknowledgementStore

        AcknowledgementStore(ctx.engine).revoke(
            ctx.tenant_id,
            _uuid(decision_id, "decision"),
            _uuid(link_id, "link"),
            actor=ctx.tenant.user_id,
        )
        return Response(status_code=204)

    return router
