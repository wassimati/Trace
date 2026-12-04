"""Explicit bounded run state machine. Ticket AI-05.

RECEIVED -> INTAKE -> IMPACT -> PROPOSING -> EVALUATING -> [REVISING] -> RANKING -> COMPLETED
Deterministic proposals come first; any LLM failure degrades to them.
"""

from __future__ import annotations

import asyncio
import uuid
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime

from app.agents.budget import BudgetedLLM
from app.agents.explainer import recommend
from app.agents.intake import investigate
from app.agents.llm_port import ProviderUnavailable
from app.agents.strategist import propose
from app.domain.actions import NoAction, PlanSource, RecoveryPlan
from app.domain.events import RunEvent, RunEventType, RunStatus
from app.domain.incident import ClarificationRequest, VehicleBreakdownIncident
from app.domain.results import Recommendation, ScenarioSummary
from app.domain.world import World
from app.recovery.greedy import greedy_plan
from app.recovery.ports import EnginePort
from app.recovery.scoring import Evaluated, rank
from app.recovery.search import search_plans
from app.recovery.tools import Toolbox


@dataclass
class RunOutcome:
    """Everything the API layer needs to build a RunView."""

    run_id: str
    status: RunStatus = RunStatus.RECEIVED
    llm_degraded: bool = False
    incident: VehicleBreakdownIncident | None = None
    clarification: ClarificationRequest | None = None
    baseline: Evaluated | None = None
    candidates: list[Evaluated] = field(default_factory=list)
    recommendation: Recommendation | None = None
    events: list[RunEvent] = field(default_factory=list)
    simulations: int = 0
    llm_calls: int = 0
    input_tokens: int = 0
    output_tokens: int = 0
    error: str | None = None

    def summaries(self) -> list[ScenarioSummary]:
        order = {e.plan.id: n for n, e in enumerate(rank(self.candidates), start=1)}
        return [
            ScenarioSummary(
                scenario_id=e.result.scenario_id,
                plan_id=e.plan.id,
                label=f"{e.plan.source.value.replace('_', ' ').title()} plan",
                source=e.plan.source,
                origin=e.result.origin,
                feasible=e.result.feasible,
                metrics=e.result.metrics,
                rank=order.get(e.plan.id),
                rejection_reason=None
                if e.result.feasible
                else "; ".join(v.message for v in e.result.violations)[:300] or "infeasible",
            )
            for e in self.candidates
        ]


async def run_recovery(
    engine: EnginePort,
    world: World,
    *,
    incident: VehicleBreakdownIncident | None = None,
    text: str | None = None,
    llm: BudgetedLLM | None = None,
    hybrid_requested: bool | None = None,
    max_simulations: int = 100,
    run_id: str | None = None,
    on_event: Callable[[RunEvent], None] | None = None,
) -> RunOutcome:
    """`llm` must be a fresh BudgetedLLM for this run, or None for deterministic mode.
    The caller enforces one active LLM run at a time."""
    run = RunOutcome(run_id=run_id or f"run-{uuid.uuid4().hex[:16]}")
    client = llm

    def emit(stage: RunStatus, kind: RunEventType, summary: str, refs=()) -> None:
        run.status = stage
        event = RunEvent(
            seq=len(run.events) + 1,
            run_id=run.run_id,
            stage=stage,
            type=kind,
            summary=summary[:300],
            refs=tuple(refs),
            at=datetime.now(UTC),
        )
        run.events.append(event)
        if on_event:
            on_event(event)

    def degrade(reason: str) -> None:
        nonlocal llm
        llm = None
        run.llm_degraded = True
        emit(run.status, RunEventType.LLM_DEGRADED, f"{reason}; using deterministic proposals")

    def record(item: Evaluated) -> None:
        run.candidates.append(item)
        r, pid = item.result, item.plan.id
        refs = [r.scenario_id, pid]
        emit(
            RunStatus.PROPOSING,
            RunEventType.PLAN_PROPOSED,
            f"{item.plan.source.value.title()} proposed {pid}.",
            [pid],
        )
        if r.feasible:
            emit(
                RunStatus.EVALUATING,
                RunEventType.PLAN_EVALUATED,
                f"{pid} feasible: EUR {r.metrics.objective_eur:g}.",
                refs,
            )
        else:
            why = r.violations[0].code.value if r.violations else "infeasible"
            emit(RunStatus.EVALUATING, RunEventType.PLAN_REJECTED, f"{pid} rejected: {why}.", refs)

    try:
        emit(RunStatus.RECEIVED, RunEventType.RUN_STARTED, "Run started")
        if hybrid_requested and llm is None:
            degrade("LLM not available")
        if incident is None:
            if not text:
                raise ValueError("incident or text required")
            run.status = RunStatus.INTAKE
            try:
                parsed = await investigate(world, text, llm)
            except ProviderUnavailable as exc:
                degrade(exc.kind.value)
                parsed = await investigate(world, text, None)
            if isinstance(parsed, ClarificationRequest):
                run.clarification = parsed
                emit(
                    RunStatus.NEEDS_CLARIFICATION,
                    RunEventType.CLARIFICATION_REQUESTED,
                    parsed.question,
                )
                return run
            incident = parsed
            emit(
                RunStatus.INTAKE,
                RunEventType.INCIDENT_PARSED,
                f"{incident.target_vehicle_id} at minute {incident.at}",
            )
        run.incident = incident

        base = await asyncio.to_thread(engine.impact, world, incident)
        base_plan = RecoveryPlan(
            id=base.plan_id, source=PlanSource.NO_ACTION, actions=(NoAction(),)
        )
        run.baseline = Evaluated(base_plan, base)
        run.candidates.append(run.baseline)
        run.simulations = 1
        emit(
            RunStatus.IMPACT,
            RunEventType.IMPACT_COMPUTED,
            f"No action: EUR {base.metrics.objective_eur:g}",
            [base.scenario_id],
        )

        run.status = RunStatus.PROPOSING
        greedy = await asyncio.to_thread(greedy_plan, engine, world, incident)
        if greedy:
            run.simulations += 1  # successful evaluation; rejected greedy tries are not counted
            record(greedy)
        found, used = await asyncio.to_thread(
            search_plans, engine, world, incident, max_simulations
        )
        run.simulations += used
        if found:
            record(found[0])

        if llm:
            tools = Toolbox(engine, world, incident)
            try:
                feedback = None
                for attempt in range(2):
                    ideas = await propose(llm, tools, base, feedback)
                    run.simulations += len(ideas)
                    for idea in ideas:
                        record(idea)
                    if any(i.result.feasible for i in ideas) or attempt:
                        break
                    feedback = [[v.message for v in i.result.violations] for i in ideas]
                    emit(RunStatus.REVISING, RunEventType.REVISION_REQUESTED, "No feasible AI plan")
            except ProviderUnavailable as exc:
                degrade(exc.kind.value)

        # identical actions from different sources share a scenario; keep every row, rank all
        ranked = rank(run.candidates)
        run.recommendation = recommend(incident, ranked[0] if ranked else None, len(run.candidates))
        emit(RunStatus.RANKING, RunEventType.RECOMMENDATION_READY, run.recommendation.headline)
        emit(RunStatus.COMPLETED, RunEventType.RUN_COMPLETED, "Run completed")
    except asyncio.CancelledError:
        emit(RunStatus.CANCELLED, RunEventType.RUN_CANCELLED, "Run cancelled")
        raise
    except Exception as exc:  # no stack traces or provider text in run state
        run.error = type(exc).__name__
        emit(RunStatus.FAILED, RunEventType.RUN_FAILED, f"Run failed: {run.error}")
    finally:
        if client:
            run.llm_calls = client.calls
            run.input_tokens, run.output_tokens = client.input_tokens, client.output_tokens
    return run
