"""Robust grid over an uncertain incident duration (minimax regret). Ticket RES-04.

The reported repair time is a guess. Take the top-k plans found for it, re-evaluate every plan
under every repair duration of a named grid, and report each plan's cost per duration and its
maximum regret (docs/implementation/FEATURE_SPECS.md §2.2):

    cost[p][s]   = engine.evaluate(world, incident with repair s, p)
    regret[p][s] = cost[p][s] - min over evaluated plans q of cost[q][s]
    max_regret   = max over s of regret[p][s]

Exactly k x |grid| evaluations. The minimax-regret plan is an alternative recommendation with
its own label: it never replaces the cost ranking. Regret is relative to the best *evaluated*
plan per duration, not to the true optimum. No probabilities, no Monte Carlo.
"""

from __future__ import annotations

from collections.abc import Callable, Sequence

from app.domain.actions import RecoveryPlan
from app.domain.incident import (
    DriverUnavailableIncident,
    Incident,
    LegDelayIncident,
    SiteDisruptionIncident,
    VehicleBreakdownIncident,
)
from app.domain.v2.adapter import snapshot_to_world, to_minor
from app.domain.v2.analysis import Provenance, RobustnessReport, RobustnessRow
from app.domain.v2.common import Money
from app.domain.v2.snapshot import WorldSnapshotV2, content_hash
from app.recovery.ports import EnginePort

DURATION_FIELD: dict[type, str] = {
    VehicleBreakdownIncident: "repair_min",
    DriverUnavailableIncident: "unavailable_min",
    LegDelayIncident: "delay_min",
    SiteDisruptionIncident: "closed_min",
}
"""The uncertain duration of each incident kind: the grid's parameter."""


class InfeasibleUnderGrid(ValueError):
    """A plan is infeasible for some grid value: it cannot be priced there, so it is dropped."""


def _eur(minor: int) -> Money:
    return Money(amount_minor=minor, currency="EUR")


def robust_grid(
    snapshot: WorldSnapshotV2,
    engine: EnginePort,
    incident: Incident,
    plans: Sequence[RecoveryPlan],
    repair_grid: Sequence[int],
    *,
    engine_version: str,
    checkpoint: Callable[[], None] = lambda: None,
) -> tuple[RobustnessReport, tuple[str, ...]]:
    """(report, ids of plans dropped because they are infeasible for some repair duration).

    Rows keep the order of `plans` (the cost ranking). Plans infeasible under any grid value
    have no price there, so they are left out of the regret comparison and listed separately.
    """
    grid = tuple(repair_grid)
    if not grid or len(set(grid)) != len(grid) or any(g <= 0 for g in grid):
        raise ValueError("repair grid must be distinct positive minutes")
    if len({p.id for p in plans}) != len(plans) or not plans:
        raise ValueError("plans must be non-empty with distinct ids")

    parameter = DURATION_FIELD[type(incident)]
    world = snapshot_to_world(snapshot).world
    cost: dict[str, list[int]] = {}
    dropped: list[str] = []
    origins: set[str] = set()
    for plan in plans:
        row: list[int] = []
        feasible = True
        for repair in grid:
            variant = incident.model_copy(update={parameter: repair})
            checkpoint()
            result = engine.evaluate(world, variant, plan)
            origins.add(result.origin.value)
            feasible &= result.feasible
            row.append(to_minor(result.metrics.objective_eur, f"{plan.id} @ {repair} min"))
        if feasible:
            cost[plan.id] = row
        else:
            dropped.append(plan.id)

    if len(origins) > 1:
        raise ValueError(f"mixed result origins in one grid: {sorted(origins)}")
    best = [min(c[i] for c in cost.values()) for i in range(len(grid))] if cost else []
    rows = tuple(
        RobustnessRow(
            plan_id=pid,
            costs=tuple(_eur(c) for c in costs),
            max_regret=_eur(max(c - b for c, b in zip(costs, best, strict=True))),
        )
        for pid, costs in cost.items()
    )
    # Ties: the earlier plan in the cost ranking wins, so the result is deterministic.
    choice = min(rows, key=lambda r: r.max_regret.amount_minor, default=None)
    report = RobustnessReport(
        provenance=Provenance(
            origin=next(iter(origins)),
            snapshot_hash=content_hash(snapshot),
            engine_version=engine_version,
        ),
        parameter=parameter,
        grid_values=grid,
        rows=rows,
        minimax_regret_plan_id=choice.plan_id if choice else None,
    )
    return report, tuple(dropped)
