"""/api/v2 AI and explanation endpoints (AI-10, AI-11, AI-12, AI-14).

The computations are Soultane's (`app.recovery.explain`, `app.recovery.my_plan`,
`app.agents.intake_v2`, `app.agents.copilot`); these handlers connect them to stored analyses.
Wired by Wassim (integration); the catalog names Soultane as owner, so he reviews them.

Rules that hold for every endpoint here:

* Every figure comes from the deterministic engine. Plans of a stored analysis are evaluated
  again and must equal the stored result (`app.platform.analysis_context`), else 409.
* The language model is optional (`settings.llm_enabled`, Gemini free tier only). It only reads
  the operator's text into a typed intent or draft; rules run first, and a provider failure or the
  daily quota (`trace_llm_take`, PostgreSQL) falls back to the rules. It never writes an answer.
* Nothing is applied or stored: a draft must still be reported (POST /incidents), an operator
  plan is evaluated read-only, a what-if is a proposal.

Same conventions as jobs_api.py: sync handlers (thread pool), platform modules imported inside the
handlers, another organization's resources are 404.
"""

from __future__ import annotations

import asyncio
import logging
from datetime import UTC, datetime
from typing import TYPE_CHECKING, Annotated

from fastapi import APIRouter, Depends, Response

from app.api.ratelimit import SlidingWindow
from app.api.v2 import catalog
from app.api.v2.context import RequestContext, requires
from app.api.v2.jobs_api import _endpoint, _route_args, _uuid
from app.api.v2.schemas import CopilotMessage, CopilotReply, IntakeRequest, MyPlanDetail
from app.domain.actions import RecoveryPlan
from app.domain.v2.analysis import ActionAttribution, ContrastiveExplanation
from app.domain.v2.incident import IncidentDraft
from app.platform.errors import TraceDomainError

if TYPE_CHECKING:
    from app.platform.analysis_context import AnalysisContext

log = logging.getLogger("trace.ai")

AI_REQUESTS_PER_MINUTE = 20
"""Per user, per API process: a guard against loops. The spend cap is the durable daily quota."""


class AiRateLimited(TraceDomainError):
    status, code = 429, "RATE_LIMITED"


class AiUnprocessable(TraceDomainError):
    status = 422

    def __init__(self, code: str, message: str, **details) -> None:
        super().__init__(message, **details)
        self.code = code


def _llm(ctx: RequestContext, validator, purpose: str):
    """The model client for one request (live through the shared daily budget, recorded
    replies, or None for the deterministic rules), wrapped so the answer's source is known."""
    from app.platform.llm_budget import model_client, shared_daily_limit

    daily = shared_daily_limit(ctx.settings, ctx.engine) if ctx.settings.llm_enabled else None
    return model_client(ctx.settings, purpose=purpose, validator=validator, daily=daily)


AI_SOURCE_HEADER = "X-TRACE-AI-Source"


def _label(response: Response, endpoint: str, source: str) -> str:
    from app.platform.ai_metrics import AI

    response.headers[AI_SOURCE_HEADER] = source
    AI.answers.inc(purpose=endpoint, source=source)
    log.info("ai answer endpoint=%s source=%s", endpoint, source)  # no content, no ids
    return source


def _context(ctx: RequestContext, analysis_id: str) -> AnalysisContext:
    from app.platform.analysis_context import load_context

    return load_context(ctx.engine, ctx.tenant_id, _uuid(analysis_id, "analysis"))


def build_ai_router() -> APIRouter:
    router = APIRouter()
    org = catalog.ORG
    limiter = SlidingWindow(AI_REQUESTS_PER_MINUTE, window_s=60.0)

    def limit(ctx: RequestContext) -> None:
        if not limiter.allow(f"{ctx.tenant_id}:{ctx.tenant.user_id}"):
            raise AiRateLimited("too many AI requests: wait a minute and try again")

    # ---------------------------------------------------------------- AI-10 why-not

    why = _endpoint("GET", org + "/analyses/{analysis_id}/why-not/{plan_id}")

    @router.get(
        why.path,
        **_route_args(
            why,
            "Why the recommended plan rather than `plan_id`: metric deltas and the decisive "
            "differences, each citing engine scenario and event ids; `grounded` is false when a "
            "figure could not be matched to the cited results. Both plans are evaluated again and "
            "must equal the stored analysis (409 otherwise). 422 SAME_PLAN for the recommended "
            "plan itself.",
        ),
    )
    def why_not(
        analysis_id: str,
        plan_id: str,
        ctx: Annotated[RequestContext, Depends(requires("analysis:read"))],
    ) -> ContrastiveExplanation:
        from app.recovery.explain import contrast

        c = _context(ctx, analysis_id)
        if plan_id == c.recommended_plan_id:
            raise AiUnprocessable("SAME_PLAN", "this is the recommended plan", plan_id=plan_id)
        alternative = c.evaluated(plan_id)
        explanation = contrast(c.world, c.recommended(), alternative)
        return explanation.model_copy(update={"provenance": c.provenance()})

    # ---------------------------------------------------------------- AI-10 attribution

    attribution = _endpoint("GET", org + "/analyses/{analysis_id}/attribution/{plan_id}")

    @router.get(
        attribution.path,
        **_route_args(
            attribution,
            "Leave-one-out: for each action of the plan, how much more the plan would cost (and "
            "how many more critical breaches) without it, evaluated by the engine. 422 "
            "PLAN_INFEASIBLE for a plan that is not allowed.",
        ),
    )
    def attribute_plan(
        analysis_id: str,
        plan_id: str,
        ctx: Annotated[RequestContext, Depends(requires("analysis:read"))],
    ) -> ActionAttribution:
        from app.recovery.explain import attribute

        c = _context(ctx, analysis_id)
        item = c.evaluated(plan_id)
        if not item.result.feasible:
            raise AiUnprocessable("PLAN_INFEASIBLE", "the plan is not allowed", plan_id=plan_id)
        found = attribute(c.port, c.world, c.incident, item)
        required = set(found.infeasible_without)
        contributions = tuple(  # D-89: required actions vs. recommendations
            x.model_copy(update={"required_for_feasibility": x.action_index in required})
            for x in found.report.contributions
        )
        return found.report.model_copy(
            update={"provenance": c.provenance(), "contributions": contributions}
        )

    # ---------------------------------------------------------------- AI-11 my plan

    mine = _endpoint("POST", org + "/analyses/{analysis_id}/my-plan")

    @router.post(
        mine.path,
        **_route_args(
            mine,
            "Evaluates the operator's own actions (`actions`; `id` and `source` are set by the "
            "server: OPERATOR) on the analysis's snapshot and incident, read-only. An invalid plan "
            "comes back infeasible with the engine's typed violations. Not stored, not "
            "approvable: to approve it, it must come out of an analysis.",
        ),
    )
    def my_plan(
        analysis_id: str,
        body: RecoveryPlan,
        ctx: Annotated[RequestContext, Depends(requires("analysis:run"))],
    ) -> MyPlanDetail:
        from app.engine.graph import world_graph
        from app.engine.recover_run import LABELS
        from app.engine.scenario_detail import scenario_detail
        from app.recovery.my_plan import evaluate_my_plan
        from app.recovery.scoring import signature

        limit(ctx)
        c = _context(ctx, analysis_id)
        # The analysis's own stored recommendation (review M-2), and only the stored plan with
        # the operator's actions, if any, re-checked: not every plan of the analysis (M-3).
        recommended = c.recommended()  # 422 NO_RECOMMENDATION when the analysis found none
        key = signature(body.actions)
        same = next((pid for pid, p in c.plans.items() if signature(p.plan.actions) == key), None)
        candidates = [c.evaluated(same)] if same is not None else []
        try:
            out = evaluate_my_plan(
                c.port, c.world, c.incident, body.actions, candidates, recommended=recommended
            )
        except ValueError as exc:  # the actions do not make a plan (e.g. NO_ACTION mixed in)
            raise AiUnprocessable("INVALID_PLAN", str(exc)) from None
        item = out.item
        summary = _summary(item, LABELS, rank=None)
        baseline = c.port.impact(c.prepared.world, c.incident)
        world = c.prepared.world
        detail = scenario_detail(
            world, world_graph(world), c.incident, item.plan, item.result, summary, baseline
        )
        return MyPlanDetail(
            **detail.model_dump(),
            comparison=out.comparison.model_copy(update={"provenance": c.provenance()}),
            matches_plan_id=item.plan.id if out.already_evaluated else None,
        )

    # ---------------------------------------------------------------- AI-12 intake

    intake = _endpoint("POST", org + "/incidents:intake")

    @router.post(
        intake.path,
        **_route_args(
            intake,
            "Free text -> an IncidentDraft for the active snapshot (to review, then report with "
            "POST /incidents). Only ids or site names written in the text are used. When "
            "something is missing: 422 CLARIFICATION_NEEDED with `question`, `missing_fields` "
            "and `candidate_ids`. Rules first; the model (if enabled) only reads the text.",
        ),
    )
    def intake_incident(
        body: IntakeRequest,
        response: Response,
        ctx: Annotated[RequestContext, Depends(requires("incident:report"))],
    ) -> IncidentDraft:
        from app.agents.intake_v2 import RawDraft, draft_incident
        from app.domain.incident import ClarificationRequest
        from app.domain.v2.adapter import snapshot_to_world
        from app.domain.v2.snapshot import WorldSnapshotV2
        from app.platform.llm_sources import source_of
        from app.platform.snapshot_store import SnapshotStore

        limit(ctx)
        store = SnapshotStore(ctx.engine)
        active = store.active(ctx.tenant_id)
        if active is None:
            raise AiUnprocessable("NO_ACTIVE_SNAPSHOT", "activate a snapshot first")
        snapshot: WorldSnapshotV2 = store.load_by_hash(ctx.tenant_id, active.content_hash)
        if snapshot.snapshot_id != body.snapshot_id:
            raise AiUnprocessable(
                "UNKNOWN_SNAPSHOT",
                "the snapshot is not the active one",
                active_snapshot_id=snapshot.snapshot_id,
            )
        llm = _llm(ctx, RawDraft, "intake")
        out = asyncio.run(
            draft_incident(
                snapshot_to_world(snapshot).world,
                body.text,
                snapshot_id=snapshot.snapshot_id,
                reported_at=datetime.now(UTC),
                llm=llm,
            )
        )
        # draft_incident uses the first valid model reply and the rules only without one
        source = _label(response, "intake", source_of(llm, model_output_used=True))
        if isinstance(out, ClarificationRequest):
            raise AiUnprocessable(
                "CLARIFICATION_NEEDED",
                out.question,
                question=out.question,
                missing_fields=list(out.missing_fields),
                candidate_ids=list(out.candidate_ids),
                answer_source=source,
            )
        return out

    # ---------------------------------------------------------------- AI-14 copilot

    copilot = _endpoint("POST", org + "/copilot/messages")

    @router.post(
        copilot.path,
        **_route_args(
            copilot,
            "A question about one analysis becomes a typed what-if that the engine evaluates "
            "(a repair time, a hold, another truck). The reply's sentences come from the engine "
            "results and cite them; `proposed_what_if` is never applied. Unsupported questions "
            "get a fixed answer listing what can be asked. Breakdown incidents only.",
        ),
    )
    def copilot_message(
        body: CopilotMessage,
        response: Response,
        ctx: Annotated[RequestContext, Depends(requires("analysis:read"))],
    ) -> CopilotReply:
        from app.agents.copilot import Intent, answer
        from app.domain.incident import VehicleBreakdownIncident
        from app.platform.llm_sources import source_of
        from app.recovery.explain import CITATION

        limit(ctx)
        c = _context(ctx, str(body.analysis_id))
        if not isinstance(c.incident, VehicleBreakdownIncident):
            raise AiUnprocessable(
                "COPILOT_BREAKDOWN_ONLY", "the assistant answers about vehicle breakdowns only"
            )
        llm = _llm(ctx, Intent, "copilot")
        reply = asyncio.run(answer(c.port, c.world, c.incident, body.text, c.candidates(), llm=llm))
        # The copilot reports parser="llm" even when the model failed; what counts is whether a
        # valid model reply became the answer: a model "unsupported" is used as such, any other
        # intent that ended unsupported was refused by the copilot's own checks.
        used = False
        if reply.parser == "llm" and llm is not None and llm.valid_reply is not None:
            intent_kind = Intent.model_validate_json(llm.valid_reply).kind
            used = reply.kind != "unsupported" or intent_kind == "unsupported"
        source = _label(
            response,
            "copilot",
            source_of(llm if reply.parser == "llm" else None, model_output_used=used),
        )
        evidence = [
            x.strip() for s in reply.statements for g in CITATION.findall(s) for x in g.split(",")
        ]
        what_if = None
        if reply.kind != "unsupported":
            what_if = {
                "kind": reply.kind,
                "actions": [a.model_dump(mode="json") for a in reply.actions],
                "grounded": reply.grounded,
                "read_by": source,
                "applied": False,
            }
        return CopilotReply(
            text="\n".join(reply.statements),
            evidence_ids=list(dict.fromkeys(evidence)),
            proposed_what_if=what_if,
            grounded=reply.kind != "unsupported" and reply.grounded,
            answer_source=source,
        )

    return router


def _summary(item, labels, *, rank):
    from app.domain.results import ScenarioSummary

    r = item.result
    return ScenarioSummary(
        scenario_id=r.scenario_id,
        plan_id=item.plan.id,
        label=labels.get(item.plan.source, item.plan.source.value.title()),
        source=item.plan.source,
        origin=r.origin,
        feasible=r.feasible,
        metrics=r.metrics,
        rank=rank,
        rejection_reason=None
        if r.feasible
        else "; ".join(v.message for v in r.violations)[:300] or "infeasible",
    )
