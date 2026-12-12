"""My Plan: the operator's own actions, judged by the same engine. Ticket AI-11."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass

from app.domain.actions import PlanSource, RecoveryAction
from app.domain.incident import Incident
from app.domain.v2.analysis import ContrastiveExplanation
from app.domain.world import World
from app.recovery.explain import contrast
from app.recovery.ports import EnginePort
from app.recovery.scoring import Evaluated, make_plan, rank, signature


@dataclass(frozen=True)
class MyPlan:
    item: Evaluated
    recommended: Evaluated
    comparison: ContrastiveExplanation
    """Recommended plan (chosen) against the operator's plan (alternative)."""
    already_evaluated: bool
    """True when a candidate has the same actions; its scenario is returned unchanged."""


def evaluate_my_plan(
    engine: EnginePort,
    world: World,
    incident: Incident,
    actions: Sequence[RecoveryAction],
    candidates: Sequence[Evaluated],
    *,
    recommended: Evaluated | None = None,
) -> MyPlan:
    """Read-only: nothing is applied. A plan that breaks a rule comes back infeasible with
    the engine's typed violations. `recommended`: the analysis's own stored recommendation
    (AI-11 review M-2); without it the best-ranked candidate is used, as before."""
    ranked = [recommended] if recommended is not None else rank(candidates)
    if not ranked:
        raise ValueError("no feasible candidate to compare with")
    key = signature(actions)
    same = next((c for c in candidates if signature(c.plan.actions) == key), None)
    if same is None:
        plan = make_plan(PlanSource.OPERATOR, actions, "Operator plan")
        item = Evaluated(plan, engine.evaluate(world, incident, plan))
    else:
        item = same
    best = ranked[0]
    return MyPlan(item, best, contrast(world, best, item), same is not None)
