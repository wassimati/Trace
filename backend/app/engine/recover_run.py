"""The deterministic recover workflow on a prepared snapshot (ENG-05, factored out in ENG-02).

    no action (impact) -> greedy_plan -> search_plans (bounded beam search) -> rank

Used by the `analysis.recover` worker handler (app.jobs.analysis_recover) and by replay
(app.platform.replay): one implementation, so a replay re-runs exactly what the worker ran.
Pure apart from the optional callbacks; no I/O, no model call. The recovery functions are
used unchanged through SnapshotEnginePort.

It also builds the run's ReplayRecord (app.engine.replay): snapshot hash, typed incident,
engine version and settings, run settings, the digest of every evaluation, the kept scenarios.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass

from app.domain.actions import NoAction, PlanSource, RecoveryPlan
from app.domain.incident import VehicleBreakdownIncident
from app.domain.results import ScenarioDetail, ScenarioSummary
from app.domain.v2.analysis import ScenarioMetricsV2
from app.engine.cache_keys import EvaluationCache, engine_settings, incident_hash, plan_hash
from app.engine.graph import world_graph
from app.engine.replay import (
    LLMOutput,
    ReplayRecord,
    RunSettings,
    ScenarioKey,
    evaluations_digest,
    incident_json,
)
from app.engine.scenario_detail import scenario_detail
from app.engine.snapshot_engine import PreparedSnapshot, SnapshotEngine
from app.engine.snapshot_port import SnapshotEnginePort
from app.recovery.greedy import greedy_plan
from app.recovery.scoring import Evaluated, rank
from app.recovery.search import search_plans

SEARCH_KEEP = 3
"""Best feasible search plans kept as scenarios (besides no action and greedy)."""
BEAM_WIDTH = 6
SEARCH_DEPTH = 4
"""Beam search shape (the search_plans defaults, passed explicitly so the replay record
states exactly what ran)."""
STRATEGY = "no_action+greedy+beam_search"
LABELS = {
    PlanSource.NO_ACTION: "No action",
    PlanSource.GREEDY: "Greedy plan",
    PlanSource.SEARCH: "Search plan",
    PlanSource.LLM: "AI plan",
}


@dataclass(frozen=True)
class ExtraCandidates:
    """What an added candidate step (the AI strategist, D-91) returns: plans it built and had
    evaluated through the same port, the validated model outputs, and its strategy name."""

    candidates: tuple[Evaluated, ...]
    llm_outputs: tuple[LLMOutput, ...]
    strategy: str


ExtraStep = Callable[
    [SnapshotEnginePort, VehicleBreakdownIncident, Evaluated, list[Evaluated]], ExtraCandidates
]
"""(port, incident, baseline, deterministic candidates) -> extra candidates. It must evaluate
through `port` (so every evaluation is counted, digested and replayable) and may not change
the deterministic candidates."""


@dataclass(frozen=True)
class ScenarioRow:
    """One evaluated scenario as stored in `analysis_scenarios`."""

    scenario_id: str
    position: int
    plan_id: str
    source: str
    feasible: bool
    rank: int | None
    metrics: ScenarioMetricsV2
    unchecked: tuple[str, ...]
    detail: ScenarioDetail


@dataclass
class RecoverRun:
    """The deterministic part of one recover analysis (shared by the handler and replay)."""

    port: SnapshotEnginePort
    baseline: Evaluated
    unique: list[Evaluated]
    best: Evaluated | None
    rows: list[ScenarioRow]
    search_used: int
    record: ReplayRecord


def compute_recover(
    engine: SnapshotEngine,
    prepared: PreparedSnapshot,
    inc: VehicleBreakdownIncident,
    budget: int,
    *,
    on_evaluation: Callable[[int], None] | None = None,
    on_stage: Callable[[str], None] | None = None,
    checkpoint: Callable[[], None] | None = None,
    cache: EvaluationCache | None = None,
    beam_width: int = BEAM_WIDTH,
    depth: int = SEARCH_DEPTH,
    keep: int = SEARCH_KEEP,
    extra: ExtraStep | None = None,
) -> RecoverRun:
    """no action -> greedy -> bounded search -> rank -> scenario rows + replay record.

    Pure apart from the callbacks. Raises DetailUnavailable / EngineInputError. Replay passes
    the recorded beam width, depth and keep; the worker uses the module defaults."""
    stage = on_stage or (lambda _: None)
    port = SnapshotEnginePort(engine, prepared, on_evaluation, cache)
    world = prepared.world
    base = port.impact(world, inc)
    baseline = Evaluated(
        RecoveryPlan(id=base.plan_id, source=PlanSource.NO_ACTION, actions=(NoAction(),)),
        base,
    )
    stage("greedy")
    greedy = greedy_plan(port, world, inc)
    stage("search")
    found, search_used = search_plans(port, world, inc, budget, beam_width=beam_width, depth=depth)

    candidates = [baseline, *([greedy] if greedy else []), *found[:keep]]
    added: ExtraCandidates | None = None
    if extra is not None:
        stage("ai proposals")
        added = extra(port, inc, baseline, list(candidates))
        candidates += list(added.candidates)
    seen: set[str] = set()
    unique = [c for c in candidates if not (c.plan.id in seen or seen.add(c.plan.id))]
    ranked = rank(unique)
    order = {e.plan.id: n for n, e in enumerate(ranked, start=1)}
    best = ranked[0] if ranked else None
    stage("ranking")

    graph = world_graph(world)
    rows: list[ScenarioRow] = []
    for position, item in enumerate(unique):
        if checkpoint is not None:
            checkpoint()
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

    record = ReplayRecord(
        snapshot_hash=prepared.snapshot_hash,
        world_id=world.world_id,
        world_version=world.version,
        incident=incident_json(inc),
        incident_hash=incident_hash(inc),
        engine_version=port.evaluations[baseline.plan.id].provenance.engine_version,
        engine_settings=engine_settings(engine.engine),
        run=RunSettings(
            strategy=STRATEGY if added is None else f"{STRATEGY}+{added.strategy}",
            max_simulations=budget,
            beam_width=beam_width,
            depth=depth,
            keep=keep,
        ),
        evaluations=evaluations_digest(port.trace),
        scenarios=tuple(
            ScenarioKey(
                plan_id=item.plan.id,
                plan_hash=plan_hash(item.plan),
                scenario_id=item.result.scenario_id,
                state_hash=item.result.state_hash,
            )
            for item in unique
        ),
        recommended_plan_id=best.plan.id if best else None,
        llm_outputs=() if added is None else added.llm_outputs,
    )
    return RecoverRun(port, baseline, unique, best, rows, search_used, record)


def result_summary(run: RecoverRun, prepared: PreparedSnapshot) -> dict:
    """The engine-derived part of the `analysis.recover/1` job result (no ids, no schema)."""
    provenance = run.port.evaluations[run.baseline.plan.id].provenance
    best = run.best
    return {
        "origin": provenance.origin.value,
        "provenance": provenance.model_dump(mode="json"),
        "recommended_plan_id": best.plan.id if best else None,
        "recommendation_basis": "best evaluated feasible alternative"
        if best
        else "no feasible plan among the evaluated plans",
        "goal_achieved": None if best is None else best.result.metrics.critical_breaches == 0,
        "scenario_count": len(run.rows),
        "search": {
            "strategy": run.record.run.strategy,
            "evaluation_budget": run.record.run.max_simulations,
            "evaluations_used": run.port.count,
            "search_evaluations": run.search_used,
            "exhaustive": False,
        },
        "not_modelled": list(prepared.not_modelled),
        "unchecked": {r.plan_id: list(r.unchecked) for r in run.rows if r.unchecked},
        "replay": run.record.dump(),
    }
