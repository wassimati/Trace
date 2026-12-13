"""/api/v2 incidents (ENG-05 slice of ENG-04) and analyses (ENG-05).

Same conventions as jobs_api.py: sync handlers (thread pool), platform modules imported
inside the handlers (the demo app runs without the `platform` dependency group), another
organization's resources are 404, never 403.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Annotated

from fastapi import APIRouter, Depends, Header, Query, Response

from app.api.errors import ApiError
from app.api.v2 import catalog
from app.api.v2.context import RequestContext, requires
from app.api.v2.jobs_api import _endpoint, _route_args, _uuid
from app.api.v2.schemas import (
    AnalysisKind,
    AnalysisMode,
    AnalysisScenario,
    AnalysisView,
    CreateAnalysis,
    IncidentView,
    Page,
)
from app.domain.results import ScenarioDetail
from app.domain.v2.analysis import SnapshotHash
from app.domain.v2.incident import IncidentDraft
from app.domain.v2.jobs import IdempotencyKey
from app.platform.errors import CapabilityUnavailable, NotFound, TraceDomainError

if TYPE_CHECKING:
    from app.platform.analysis_store import AnalysisRecord
    from app.platform.incident_store import IncidentRecord


class InvalidAnalysisRequest(TraceDomainError):
    status, code = 422, "VALIDATION_ERROR"


def _incident_view(r: IncidentRecord) -> IncidentView:
    return IncidentView(
        incident_uuid=r.incident_uuid,
        draft=r.draft.model_dump(mode="json"),
        created_at=r.created_at,
    )


def _analysis_view(r: AnalysisRecord) -> AnalysisView:
    return AnalysisView(
        analysis_id=r.analysis_id,
        kind=AnalysisKind(r.kind),
        job=r.job,
        snapshot_hash=r.snapshot_hash,
        mode=AnalysisMode(r.mode),
        scenarios=[
            AnalysisScenario(
                scenario_id=s.scenario_id,
                plan_id=s.plan_id,
                metrics=s.metrics,
                feasible=s.feasible,
                source=s.source,
            )
            for s in r.scenarios
        ],
        recommended_plan_id=r.recommended_plan_id,
    )


def _validated(model, value, field: str):
    from pydantic import TypeAdapter, ValidationError

    try:
        return TypeAdapter(model).validate_python(value)
    except ValidationError as exc:
        raise InvalidAnalysisRequest(
            f"invalid {field}", errors=[{"loc": [field], "msg": exc.errors()[0]["msg"]}]
        ) from None


def build_analyses_router() -> APIRouter:
    router = APIRouter()
    org = catalog.ORG

    # ------------------------------------------------------------------ incidents

    report = _endpoint("POST", org + "/incidents")

    @router.post(
        report.path,
        **_route_args(
            report,
            "Kinds: VEHICLE_BREAKDOWN, DRIVER_UNAVAILABLE (subject: vehicle / driver; "
            "expected_duration_min null = rest of horizon), LEG_DELAY, SITE_DISRUPTION (subject: "
            "leg / site; expected_duration_min required, else 422 DURATION_REQUIRED; a delay "
            "reported after the leg's planned arrival is 422 INCIDENT_AFTER_ARRIVAL). The draft "
            "must name the active snapshot (409 SNAPSHOT_NOT_ACTIVE / NO_ACTIVE_SNAPSHOT), an "
            "entity of it (422 UNKNOWN_SUBJECT) and a minute inside its horizon and <= 2880 (422 "
            "INCIDENT_OUTSIDE_HORIZON / INCIDENT_TIME_NOT_SUPPORTED). With an Idempotency-Key "
            "header, a replay returns 200 with the stored incident; a different draft is 409.",
            replay=True,
        ),
    )
    def report_incident(
        body: IncidentDraft,
        response: Response,
        ctx: Annotated[RequestContext, Depends(requires("incident:report"))],
        idempotency_key: Annotated[str | None, Header(alias="Idempotency-Key")] = None,
    ) -> IncidentView:
        from app.platform.incident_store import IncidentStore

        if idempotency_key is not None:
            _validated(IdempotencyKey, idempotency_key, "Idempotency-Key")
        record, created = IncidentStore(ctx.engine).create(
            ctx.tenant_id,
            body,
            idempotency_key=idempotency_key,
            created_by=ctx.tenant.user_id,
        )
        response.status_code = 201 if created else 200
        return _incident_view(record)

    listing = _endpoint("GET", org + "/incidents")

    @router.get(listing.path, **_route_args(listing, "Newest first."))
    def list_incidents(
        ctx: Annotated[RequestContext, Depends(requires("analysis:read"))],
        cursor: Annotated[str | None, Query(max_length=200)] = None,
        limit: Annotated[int, Query(ge=1, le=200)] = 50,
    ) -> Page[IncidentView]:
        from app.platform.incident_store import IncidentStore

        rows, next_cursor = IncidentStore(ctx.engine).list(
            ctx.tenant_id, cursor=cursor, limit=limit
        )
        return Page[IncidentView](items=[_incident_view(r) for r in rows], next_cursor=next_cursor)

    # ------------------------------------------------------------------ analyses

    create = _endpoint("POST", org + "/analyses")
    create_args = _route_args(
        create,
        "kind `recover` runs the deterministic recover analysis on the worker (no action, "
        "greedy, bounded beam search, ranked: the best evaluated feasible alternative, never "
        "a claimed optimum); it needs `incident_uuid`. `n1_scan` (no `incident_uuid`, else "
        "422) and `robustness` (needs `incident_uuid`) run on the worker and store one typed "
        "report as `job.result.report` (schema analysis.<kind>/1). `safety_envelope` (RES-03) "
        "needs `incident_uuid` and `plan` (a scenario of a succeeded recover analysis of that "
        "incident and snapshot; 422 UNKNOWN_PLAN otherwise). Each report kind answers 501 "
        "NOT_IMPLEMENTED until its computation is registered (RES-02 / RES-04, Aya 2). "
        "202: new analysis with its queued job; 200: idempotent replay (same key, same "
        "request); 409 IDEMPOTENCY_CONFLICT, SNAPSHOT_NOT_ACTIVE, NO_ACTIVE_SNAPSHOT, "
        "INCIDENT_SNAPSHOT_MISMATCH; 422 UNKNOWN_INCIDENT; 429 too many active jobs. Follow "
        "progress with GET /jobs/{job.job_id}/events (SSE).",
        replay=True,
    )
    create_args["responses"][501] = {
        "model": ApiError,
        "description": "Planned, not implemented yet (NOT_IMPLEMENTED)",
    }

    @router.post(create.path, **create_args)
    def create_analysis(
        body: CreateAnalysis,
        response: Response,
        ctx: Annotated[RequestContext, Depends(requires("analysis:run"))],
    ) -> AnalysisView:
        from app.jobs.analysis_reports import REPORT_KINDS, compute_for
        from app.platform.analysis_store import (
            NEEDS_INCIDENT,
            NEEDS_PLAN,
            AnalysisStore,
            NewAnalysis,
        )

        kind = body.kind.value
        if kind in REPORT_KINDS and compute_for(kind) is None:
            raise CapabilityUnavailable(
                f"analysis kind {kind} is not implemented yet",
                ticket=REPORT_KINDS[kind].ticket,
                owner=REPORT_KINDS[kind].owner,
            )
        if kind in NEEDS_INCIDENT and body.incident_uuid is None:
            raise InvalidAnalysisRequest(
                f"a {kind} analysis needs incident_uuid",
                errors=[{"loc": ["incident_uuid"], "msg": f"required for kind {kind}"}],
            )
        if kind not in NEEDS_INCIDENT and body.incident_uuid is not None:
            raise InvalidAnalysisRequest(
                f"a {kind} analysis takes no incident_uuid",
                errors=[{"loc": ["incident_uuid"], "msg": f"must be null for kind {kind}"}],
            )
        if body.mode == AnalysisMode.AI_ASSISTED and kind != "recover":
            raise InvalidAnalysisRequest(
                "only a recover analysis has an AI-assisted mode",
                errors=[{"loc": ["mode"], "msg": "ai_assisted needs kind recover"}],
            )
        if kind in NEEDS_PLAN and body.plan is None:
            raise InvalidAnalysisRequest(
                f"a {kind} analysis needs plan",
                errors=[{"loc": ["plan"], "msg": f"required for kind {kind}"}],
            )
        if kind not in NEEDS_PLAN and body.plan is not None:
            raise InvalidAnalysisRequest(
                f"a {kind} analysis takes no plan",
                errors=[{"loc": ["plan"], "msg": f"must be null for kind {kind}"}],
            )
        _validated(SnapshotHash, body.snapshot_hash, "snapshot_hash")
        _validated(IdempotencyKey, body.idempotency_key, "idempotency_key")
        record, created = AnalysisStore(ctx.engine).create(
            ctx.tenant_id,
            NewAnalysis(
                kind=body.kind.value,
                incident_uuid=body.incident_uuid,
                snapshot_hash=body.snapshot_hash,
                idempotency_key=body.idempotency_key,
                plan_analysis_id=None if body.plan is None else body.plan.analysis_id,
                plan_id=None if body.plan is None else body.plan.plan_id,
                mode=body.mode.value,
            ),
            max_simulations=ctx.settings.trace_analysis_max_simulations,
            created_by=ctx.tenant.user_id,
            max_active=ctx.settings.trace_job_max_active_per_tenant,
        )
        response.status_code = 202 if created else 200
        return _analysis_view(record)

    get = _endpoint("GET", org + "/analyses/{analysis_id}")

    @router.get(
        get.path,
        **_route_args(
            get,
            "While the job runs, `scenarios` is empty; they appear, all at once, when "
            "`job.status` is `succeeded`. Provenance (origin, snapshot hash, engine version), "
            "search budget and usage, unchecked loads and not-modelled inputs are in "
            "`job.result` (schema analysis.recover/1). For `n1_scan` and `robustness`, "
            "`scenarios` stays empty and the typed report is `job.result.report` (schema "
            "analysis.<kind>/1). `pareto` and `coverage` are not produced by ENG-05 (AI-* "
            "tickets).",
        ),
    )
    def get_analysis(
        analysis_id: str, ctx: Annotated[RequestContext, Depends(requires("analysis:read"))]
    ) -> AnalysisView:
        from app.platform.analysis_store import AnalysisStore

        record = AnalysisStore(ctx.engine).get(ctx.tenant_id, _uuid(analysis_id, "analysis"))
        if record is None:
            raise NotFound("analysis not found")
        return _analysis_view(record)

    scenario = _endpoint("GET", org + "/analyses/{analysis_id}/scenarios/{scenario_id}")

    @router.get(
        scenario.path,
        **_route_args(
            scenario,
            "The v1-shaped ScenarioDetail (plan, result with timings, events and causal paths, "
            "graph overlay). Money in the detail is in EUR for display; the authoritative "
            "figures are the integer `metrics` of the analysis scenario.",
        ),
    )
    def get_scenario(
        analysis_id: str,
        scenario_id: str,
        ctx: Annotated[RequestContext, Depends(requires("analysis:read"))],
    ) -> ScenarioDetail:
        from app.platform.analysis_store import AnalysisStore

        detail = AnalysisStore(ctx.engine).scenario(
            ctx.tenant_id, _uuid(analysis_id, "analysis"), scenario_id[:64]
        )
        if detail is None:
            raise NotFound("scenario not found")
        return detail

    return router
