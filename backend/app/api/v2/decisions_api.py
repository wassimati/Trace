"""/api/v2 decisions (ENG-06): approve a stored evaluated plan; read the decision log.

Same seams as the other v2 routers (identity through `requires`, CSRF header on writes,
404 across tenants, platform modules imported lazily).
"""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, Query, Request, Response

from app.api.v2 import catalog
from app.api.v2.context import RequestContext, requires
from app.api.v2.jobs_api import _endpoint, _route_args
from app.api.v2.schemas import Page
from app.domain.v2.decisions import DecisionApprovalRequest, DecisionRecord
from app.platform.errors import TraceDomainError

_OUTCOME_BY_CODE = {
    "STALE_SNAPSHOT": "stale",
    "DECISION_EXISTS": "conflict",
    "IDEMPOTENCY_CONFLICT": "conflict",
    "OBJECTIVE_MISMATCH": "conflict",
    "EVALUATION_CHANGED": "conflict",
    "ENGINE_VERSION_CHANGED": "conflict",
    "ANALYSIS_NOT_COMPLETE": "conflict",
    "MISSING_PROVENANCE": "conflict",
    "FORBIDDEN": "forbidden",
    "APPROVAL_LIMIT_EXCEEDED": "forbidden",
    "OUTSIDE_SITE_SCOPE": "forbidden",
    "UNVERIFIED_CONSTRAINTS": "unverified_constraints",
    "PLAN_INFEASIBLE": "infeasible",
    "NOT_FOUND": "not_found",
}


def build_decisions_router() -> APIRouter:
    router = APIRouter()
    org = catalog.ORG

    approve = _endpoint("POST", org + "/decisions")

    @router.post(
        approve.path,
        **_route_args(
            approve,
            "Approves one stored plan of a succeeded analysis (never client-supplied actions "
            "or metrics). The server re-evaluates the plan on its snapshot and requires: the "
            "snapshot is still active and the network records still compile to it (409 "
            "STALE_SNAPSHOT, with `changed` entities); the fresh evaluation equals the stored "
            "one (409 EVALUATION_CHANGED / ENGINE_VERSION_CHANGED) and `expected_objective` "
            "(409 OBJECTIVE_MISMATCH); the plan is feasible (422 PLAN_INFEASIBLE) and every "
            "applicable hard constraint was verified (422 UNVERIFIED_CONSTRAINTS); objective "
            "within the approval limit and sites within the scope (403 "
            "APPROVAL_LIMIT_EXCEEDED / OUTSIDE_SITE_SCOPE); no other approved decision on the "
            "snapshot (409 DECISION_EXISTS). 201 new decision; 200 idempotent replay (same "
            "key, same body); 409 IDEMPOTENCY_CONFLICT. Requires the X-TRACE-CSRF: 1 header. "
            "Approval is not execution: nothing is dispatched.",
            replay=True,
        ),
    )
    def approve_plan(
        body: DecisionApprovalRequest,
        request: Request,
        response: Response,
        ctx: Annotated[RequestContext, Depends(requires("decision:approve"))],
    ) -> DecisionRecord:
        from app.platform.decision_store import DecisionStore

        metrics = getattr(request.app.state, "metrics", None)
        try:
            record, created = DecisionStore(ctx.engine).approve(ctx.tenant, body)
        except TraceDomainError as exc:
            if metrics is not None:
                metrics.decision(_OUTCOME_BY_CODE.get(exc.code, "invalid"))
            raise
        except Exception:
            if metrics is not None:
                metrics.decision("error")
            raise
        if metrics is not None:
            metrics.decision("approved" if created else "replayed")
        response.status_code = 201 if created else 200
        return record

    log = _endpoint("GET", org + "/decisions")

    @router.get(
        log.path,
        **_route_args(
            log,
            "Append-only decision log, newest first (chain sequence). Each record carries "
            "`previous_record_hash` and `record_hash` (sha256 chain per tenant): "
            "tamper-evident, not tamper-proof.",
        ),
    )
    def list_decisions(
        ctx: Annotated[RequestContext, Depends(requires("decision:read"))],
        cursor: Annotated[str | None, Query(max_length=200)] = None,
        limit: Annotated[int, Query(ge=1, le=200)] = 50,
    ) -> Page[DecisionRecord]:
        from app.platform.decision_store import DecisionStore

        rows, next_cursor = DecisionStore(ctx.engine).list(
            ctx.tenant_id, cursor=cursor, limit=limit
        )
        return Page[DecisionRecord](items=rows, next_cursor=next_cursor)

    return router
