"""Transparent ranking. Ticket DEC-01.

Order: objective_eur, critical_breaches, fewer actions, shorter total hold, plan id.
Infeasible plans are never ranked. "Best evaluated", never globally optimal.
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Iterable
from dataclasses import dataclass

from app.domain.actions import HoldDeparture, PlanSource, RecoveryAction, RecoveryPlan
from app.domain.results import SimulationResult


@dataclass(frozen=True)
class Evaluated:
    plan: RecoveryPlan
    result: SimulationResult


def signature(actions: Iterable[RecoveryAction]) -> str:
    """Order-independent digest of a set of actions."""
    items = sorted(json.dumps(a.model_dump(mode="json"), sort_keys=True) for a in actions)
    return hashlib.sha256("|".join(items).encode()).hexdigest()[:10]


def make_plan(source: PlanSource, actions, rationale: str = "") -> RecoveryPlan:
    return RecoveryPlan(
        id=f"P-{source.value}-{signature(actions)}",
        source=source,
        actions=tuple(actions),
        rationale=rationale[:500],
    )


def rank_key(item: Evaluated):
    hold = sum(a.minutes for a in item.plan.actions if isinstance(a, HoldDeparture))
    metrics = item.result.metrics
    return (
        metrics.objective_eur,
        metrics.critical_breaches,
        len(item.plan.actions),
        hold,
        item.plan.id,
    )


def rank(items: Iterable[Evaluated]) -> list[Evaluated]:
    return sorted((i for i in items if i.result.feasible), key=rank_key)
