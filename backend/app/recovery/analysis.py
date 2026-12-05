"""Pareto set and search coverage over engine-evaluated plans. Ticket AI-09.

Pure functions producing the v2 contracts ParetoResult and SearchCoverage. They do not change
the v1 ranking (scoring.rank): the v1 demo recommendation is unaffected.
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass
from itertools import combinations
from math import inf

from app.data.snapshot_generator import EPOCH
from app.domain.actions import NoAction, PlanSource
from app.domain.events import SimulationEventType
from app.domain.incident import Incident
from app.domain.results import SimulationResult
from app.domain.v2.adapter import to_minor, world_to_snapshot
from app.domain.v2.analysis import ParetoResult, Provenance, ScenarioMetricsV2, SearchCoverage
from app.domain.v2.common import Money
from app.domain.v2.snapshot import content_hash
from app.domain.world import World
from app.engine.simulator import ENGINE_VERSION
from app.recovery.ports import EnginePort
from app.recovery.scoring import Evaluated, make_plan, rank, signature
from app.recovery.search import candidate_actions, search_plans

OBJECTIVES = ("objective", "critical_breaches", "total_late_min", "action_count")
TIE_BREAK = (
    "critical_breaches",
    "objective",
    "total_late_min",
    "action_count",
    "min_slack_min (larger first)",
    "plan_id",
)


def min_slack(result: SimulationResult) -> int | None:
    """Smallest slack on any connection that was made. None if no connection was made."""
    slacks = [
        int(e.detail["slack_min"])
        for e in result.events
        if e.type == SimulationEventType.TRANSFER_READY and e.detail.get("made")
    ]
    return min(slacks, default=None)


def metrics_v2(item: Evaluated) -> ScenarioMetricsV2:
    m = item.result.metrics

    def money(value: float) -> Money:
        return Money(amount_minor=to_minor(value, "metric"))

    return ScenarioMetricsV2(
        objective=money(m.objective_eur),
        action_cost=money(m.action_cost_eur),
        penalty=money(m.penalty_eur),
        on_time=m.on_time,
        late=m.late,
        unfulfilled=m.unfulfilled,
        critical_breaches=m.critical_breaches,
        hard_violations=m.hard_violations,
        total_late_min=sum(o.late_min for o in item.result.shipment_outcomes),
        min_slack_min=min_slack(item.result),
        action_count=sum(not isinstance(a, NoAction) for a in item.plan.actions),
    )


def _axes(m: ScenarioMetricsV2) -> tuple[int, ...]:
    return (m.objective.amount_minor, m.critical_breaches, m.total_late_min, m.action_count)


def dominates(a: ScenarioMetricsV2, b: ScenarioMetricsV2) -> bool:
    x, y = _axes(a), _axes(b)
    return x != y and all(i <= j for i, j in zip(x, y, strict=True))


def _order(plan_id: str, m: ScenarioMetricsV2) -> tuple:
    # no connection made means there is no slack to protect: it sorts last among equals
    slack = -inf if m.min_slack_min is None else m.min_slack_min
    return (
        m.critical_breaches,
        m.objective.amount_minor,
        m.total_late_min,
        m.action_count,
        -slack,
        plan_id,
    )


def provenance(world: World, item: Evaluated) -> Provenance:
    return Provenance(
        origin=item.result.origin,
        snapshot_hash=content_hash(world_to_snapshot(world, epoch=EPOCH)),
        engine_version=ENGINE_VERSION,
    )


def pareto(world: World, items: Iterable[Evaluated]) -> ParetoResult:
    """Front of the *evaluated* feasible plans. Plans with the same actions count once."""
    unique: dict[str, Evaluated] = {}
    for item in sorted(items, key=lambda i: i.plan.id):
        if item.result.feasible:
            unique.setdefault(signature(item.plan.actions), item)
    if not unique:
        raise ValueError("no feasible evaluated plan")
    metrics = {i.plan.id: metrics_v2(i) for i in unique.values()}
    front = [
        p for p, m in metrics.items() if not any(dominates(other, m) for other in metrics.values())
    ]
    front.sort(key=lambda p: _order(p, metrics[p]))
    return ParetoResult(
        provenance=provenance(world, next(iter(unique.values()))),
        objectives=OBJECTIVES,
        frontier=tuple(front),
        dominated=tuple(sorted(set(metrics) - set(front))),
        tie_break=TIE_BREAK,
        chosen_plan_id=front[0],
    )


def bounded_search(
    engine: EnginePort,
    world: World,
    incident: Incident,
    budget: int = 100,
    *,
    beam_width: int = 6,
    depth: int = 4,
) -> tuple[list[Evaluated], SearchCoverage]:
    stats: dict[str, int] = {}
    found, used = search_plans(
        engine, world, incident, budget, beam_width=beam_width, depth=depth, stats=stats
    )
    return found, SearchCoverage(
        strategy="beam",
        evaluation_budget=budget,
        evaluations_used=used,
        nodes_expanded=stats["nodes_expanded"],
        pruned=stats["pruned"],
        exhaustive=False,
    )


@dataclass(frozen=True)
class Certificate:
    """`coverage.exhaustive` is True only if every plan of the space was evaluated. The claim
    is then "best within these candidate actions and this depth", never "optimal"."""

    coverage: SearchCoverage
    actions: int
    depth: int
    space_size: int
    found: list[Evaluated]


def enumerate_plans(
    engine: EnginePort,
    world: World,
    incident: Incident,
    max_evaluations: int,
    *,
    depth: int = 4,
) -> Certificate:
    """Evaluate every set of 1..depth candidate actions (order does not change a result)."""
    actions = candidate_actions(engine, world, incident)
    space: dict[str, tuple] = {}
    for size in range(1, depth + 1):
        for combo in combinations(actions, size):
            space.setdefault(signature(combo), combo)
    found: list[Evaluated] = []
    used = 0
    for combo in space.values():
        if used >= max_evaluations:
            break
        plan = make_plan(PlanSource.SEARCH, combo, "Enumeration")
        result = engine.evaluate(world, incident, plan)
        used += 1
        if result.feasible:
            found.append(Evaluated(plan, result))
    coverage = SearchCoverage(
        strategy="enumeration",
        evaluation_budget=max_evaluations,
        evaluations_used=used,
        exhaustive=used == len(space),
    )
    return Certificate(coverage, len(actions), depth, len(space), rank(found))
