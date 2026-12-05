"""`analysis.recover`: the deterministic recover analysis on the worker (ENG-05).

Input: one stored incident and the immutable snapshot it was reported on (by content hash).
Workflow: the existing recovery functions, on ENG-01's snapshot engine through
`SnapshotEnginePort`, with nothing re-implemented:

    no action (impact) -> greedy_plan -> search_plans (bounded beam search) -> rank

Output: the evaluated scenarios (no action, greedy, the best `SEARCH_KEEP` search plans),
each with integer-money `ScenarioMetricsV2` and the v1-shaped `ScenarioDetail`, and the
**best evaluated feasible alternative** (`rank`: objective, critical breaches, action count,
total hold, plan id). It is never claimed to be a global optimum: the search is bounded and
`search.exhaustive` is always false.

Rows and job result commit in the worker's fenced success transaction (`Finalize`).

AI proposals are not part of this handler: `app.jobs` may not import `app.agents`
(architecture rule). Soultane's AI integration adds them as typed, engine-evaluated
candidates (docs/team/ENG05_ANALYSES_GUIDE.md).
"""

from __future__ import annotations

import time
from typing import Annotated
from uuid import UUID

from pydantic import Field

from app.domain.actions import NoAction, PlanSource, RecoveryPlan
from app.domain.results import ScenarioSummary
from app.domain.v2.analysis import SnapshotHash
from app.domain.v2.common import V2Model
from app.domain.v2.jobs import JobKind
from app.engine.graph import world_graph
from app.engine.scenario_detail import scenario_detail
from app.engine.snapshot_engine import SnapshotEngine, SnapshotInvalid
from app.engine.snapshot_port import (
    DetailUnavailable,
    IncidentNotSupported,
    SnapshotEnginePort,
    engine_incident,
)
from app.jobs.handlers import Cancelled, Finalize, JobContext, JobSpec, PermanentError, register
from app.jobs.metrics import WORKER
from app.platform.analysis_store import RESULT_SCHEMA, AnalysisStore, ScenarioRow
from app.recovery.greedy import greedy_plan
from app.recovery.ports import EngineInputError
from app.recovery.scoring import Evaluated, rank
from app.recovery.search import search_plans

SEARCH_KEEP = 3
"""Best feasible search plans kept as scenarios (besides no action and greedy)."""
PROGRESS_EVERY = 10
"""A PROGRESS event (one small transaction) every N engine evaluations, at most every 0.25 s.
The cancellation / timeout / lease checkpoint runs before every evaluation."""

LABELS = {
    PlanSource.NO_ACTION: "No action",
    PlanSource.GREEDY: "Greedy plan",
    PlanSource.SEARCH: "Search plan",
}


class RecoverJob(V2Model):
    analysis_id: UUID
    incident_uuid: UUID
    snapshot_hash: SnapshotHash
    max_simulations: Annotated[int, Field(ge=10, le=1000, strict=True)] = 100
    """Engine evaluations the beam search may spend (TRACE_ANALYSIS_MAX_SIMULATIONS)."""


def recover(ctx: JobContext, p: RecoverJob) -> Finalize:
    """The handler, timed for trace_analysis_recover_seconds (PLT-06)."""
    started = time.monotonic()
    try:
        out = _recover(ctx, p)
    except Cancelled:
        WORKER.recover_seconds.observe(time.monotonic() - started, result="cancelled")
        raise
    except Exception:
        WORKER.recover_seconds.observe(time.monotonic() - started, result="error")
        raise
    found = out.result["recommended_plan_id"] is not None
    WORKER.recover_seconds.observe(
        time.monotonic() - started, result="feasible_found" if found else "no_feasible"
    )
    WORKER.engine_evaluations.inc(out.result["search"]["evaluations_used"])
    return out


def _recover(ctx: JobContext, p: RecoverJob) -> Finalize:
    store = AnalysisStore(ctx.engine)
    incident, exists = store.incident_and_request(ctx.tenant_id, p.analysis_id)
    if not exists:
        raise PermanentError("ANALYSIS_NOT_FOUND", "the analysis row of this job does not exist")
    if incident is None or incident.incident_uuid != p.incident_uuid:
        raise PermanentError("UNKNOWN_INCIDENT", "the incident of this analysis does not exist")
    snapshot = ctx.load_snapshot(p.snapshot_hash)
    engine = SnapshotEngine()
    try:
        prepared = engine.prepare(snapshot)
    except SnapshotInvalid as exc:
        raise PermanentError("SNAPSHOT_INVALID", str(exc)[:300]) from None
    if prepared.snapshot_hash != p.snapshot_hash:  # load_by_hash re-checked it; belt and braces
        raise PermanentError("SNAPSHOT_HASH_MISMATCH", "snapshot content does not match its hash")
    try:
        inc = engine_incident(incident.draft, p.incident_uuid, snapshot)
    except IncidentNotSupported as exc:
        raise PermanentError(exc.code, str(exc)[:300]) from None

    budget = p.max_simulations
    stage = ["no action"]
    last_report = [0.0]

    def on_evaluation(done: int) -> None:
        ctx.checkpoint()  # Cancelled / JobTimeout / LeaseLost stop the analysis here
        now = time.monotonic()
        if done and done % PROGRESS_EVERY == 0 and now - last_report[0] >= 0.25:
            last_report[0] = now
            ctx.progress(
                min(done / (budget + 2), 0.99),
                f"{stage[0]}: {done} engine evaluations (search budget {budget})",
            )

    port = SnapshotEnginePort(engine, prepared, on_evaluation)
    world = prepared.world
    ctx.progress(0.0, "evaluating the incident without action")
    try:
        base = port.impact(world, inc)
        baseline = Evaluated(
            RecoveryPlan(id=base.plan_id, source=PlanSource.NO_ACTION, actions=(NoAction(),)),
            base,
        )
        stage[0] = "greedy"
        greedy = greedy_plan(port, world, inc)
        stage[0] = "search"
        found, search_used = search_plans(port, world, inc, budget)
    except DetailUnavailable as exc:
        raise PermanentError("RESULT_CONTRACT_LIMIT", str(exc)[:300]) from None
    except EngineInputError as exc:
        raise PermanentError("ENGINE_INPUT_ERROR", str(exc)[:300]) from None

    candidates = [baseline, *([greedy] if greedy else []), *found[:SEARCH_KEEP]]
    seen: set[str] = set()
    unique = [c for c in candidates if not (c.plan.id in seen or seen.add(c.plan.id))]
    ranked = rank(unique)
    order = {e.plan.id: n for n, e in enumerate(ranked, start=1)}
    best = ranked[0] if ranked else None
    ctx.progress(0.99, f"ranking {len(unique)} evaluated plans")

    graph = world_graph(world)
    rows: list[ScenarioRow] = []
    for position, item in enumerate(unique):
        ctx.checkpoint()
        ev = port.evaluations[item.plan.id]
        assert ev.feasible == item.result.feasible  # same run, two views
        summary = ScenarioSummary(
            scenario_id=item.result.scenario_id,
            plan_id=item.plan.id,
            label=LABELS.get(item.plan.source, item.plan.source.value.title()),
            source=item.plan.source,
            origin=item.result.origin,
            feasible=item.result.feasible,
            metrics=item.result.metrics,
            rank=order.get(item.plan.id),
            rejection_reason=None
            if item.result.feasible
            else "; ".join(v.message for v in item.result.violations)[:300] or "infeasible",
        )
        rows.append(
            ScenarioRow(
                scenario_id=item.result.scenario_id,
                position=position,
                plan_id=item.plan.id,
                source=item.plan.source.value,
                feasible=item.result.feasible,
                rank=order.get(item.plan.id),
                metrics=ev.metrics,
                unchecked=ev.unchecked,
                detail=scenario_detail(world, graph, inc, item.plan, item.result, summary, base),
            )
        )

    provenance = port.evaluations[baseline.plan.id].provenance
    recommended = best.plan.id if best else None
    result = {
        "schema": RESULT_SCHEMA,
        "analysis_id": str(p.analysis_id),
        "origin": provenance.origin.value,
        "provenance": provenance.model_dump(mode="json"),
        "incident_uuid": str(p.incident_uuid),
        "recommended_plan_id": recommended,
        "recommendation_basis": "best evaluated feasible alternative"
        if best
        else "no feasible plan among the evaluated plans",
        "goal_achieved": None if best is None else best.result.metrics.critical_breaches == 0,
        "scenario_count": len(rows),
        "search": {
            "strategy": "no_action+greedy+beam_search",
            "evaluation_budget": budget,
            "evaluations_used": port.count,
            "search_evaluations": search_used,
            "exhaustive": False,
        },
        "not_modelled": list(prepared.not_modelled),
        "unchecked": {r.plan_id: list(r.unchecked) for r in rows if r.unchecked},
    }

    def write(conn) -> None:
        AnalysisStore.write_result(
            conn,
            p.analysis_id,
            rows,
            recommended_plan_id=recommended,
            engine_version=provenance.engine_version,
        )

    return Finalize(result, write)


register(
    JobSpec(
        JobKind.ANALYSIS_RECOVER,
        RecoverJob,
        recover,
        permission="analysis:run",
        timeout_s=600,
        direct=False,
    )
)
