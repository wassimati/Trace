"""/api/v2 resilience reads (RES-02, RES-04, Aya 2).

The reports are computed by the worker (`app.resilience.jobs`, registered with
`app.jobs.analysis_reports`) and stored as the job result; these handlers only read them back,
re-validated against the typed contract. Same conventions as jobs_api.py: sync handlers,
platform modules imported inside the handlers, another organization's resources are 404.
"""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends

from app.api.v2 import catalog
from app.api.v2.context import RequestContext, requires
from app.api.v2.jobs_api import _endpoint, _route_args, _uuid
from app.domain.v2.analysis import RobustnessReport, SafetyEnvelope, VulnerabilityReport
from app.platform.errors import NotFound


def build_resilience_router() -> APIRouter:
    router = APIRouter()
    org = catalog.ORG

    vulns = _endpoint("GET", org + "/vulnerabilities")

    @router.get(
        vulns.path,
        **_route_args(
            vulns,
            "The newest succeeded `n1_scan` analysis on the active snapshot (404 when none, "
            "or when the snapshot changed since). Costs are the best *evaluated* recovery.",
        ),
    )
    def latest_vulnerabilities(
        ctx: Annotated[RequestContext, Depends(requires("analysis:read"))],
    ) -> VulnerabilityReport:
        from app.platform.analysis_store import AnalysisStore
        from app.platform.snapshot_store import SnapshotStore

        active = SnapshotStore(ctx.engine).active(ctx.tenant_id)
        if active is None:
            raise NotFound("no active snapshot")
        found = AnalysisStore(ctx.engine).latest_report(
            ctx.tenant_id, "n1_scan", active.content_hash
        )
        if found is None:
            raise NotFound("no vulnerability report for the active snapshot")
        return VulnerabilityReport.model_validate(found.report)

    envelope = _endpoint("GET", org + "/safety-envelope")

    @router.get(
        envelope.path,
        **_route_args(
            envelope,
            "The newest succeeded `safety_envelope` analysis on the active snapshot (404 when "
            "none, or when the snapshot changed since). Start one with POST /analyses "
            "(kind `safety_envelope`, `incident_uuid` and `plan`); `plan_id` says which plan it "
            "describes. Per connection: THRESHOLD (minutes absorbed, to 1 min), LOWER_BOUND (at "
            "least the probe limit), NON_MONOTONE (the outcome changes and changes back: the "
            "grid, no number) or UNAVAILABLE with a reason.",
        ),
    )
    def latest_safety_envelope(
        ctx: Annotated[RequestContext, Depends(requires("analysis:read"))],
    ) -> SafetyEnvelope:
        from app.platform.analysis_store import AnalysisStore
        from app.platform.snapshot_store import SnapshotStore

        active = SnapshotStore(ctx.engine).active(ctx.tenant_id)
        if active is None:
            raise NotFound("no active snapshot")
        found = AnalysisStore(ctx.engine).latest_report(
            ctx.tenant_id, "safety_envelope", active.content_hash
        )
        if found is None:
            raise NotFound("no safety envelope for the active snapshot")
        return SafetyEnvelope.model_validate(found.report)

    robust = _endpoint("GET", org + "/analyses/{analysis_id}/robustness")

    @router.get(
        robust.path,
        **_route_args(robust, "404 until the `robustness` analysis has succeeded."),
    )
    def robustness_report(
        analysis_id: str,
        ctx: Annotated[RequestContext, Depends(requires("analysis:read"))],
    ) -> RobustnessReport:
        from app.platform.analysis_store import AnalysisStore

        report = AnalysisStore(ctx.engine).report(
            ctx.tenant_id, _uuid(analysis_id, "analysis"), "robustness"
        )
        if report is None:
            raise NotFound("robustness report not found")
        return RobustnessReport.model_validate(report)

    return router
