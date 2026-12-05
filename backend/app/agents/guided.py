"""Search-guided AI revision with baseline retention (AI_PLAN.md (c)). Ticket AI-07.

Experimental: not used by the v1 orchestrator until the promotion gate passes (AI-08).
The deterministic pool is built first and is never removed: the AI can only add candidates.
Model output is parsed into typed plans and evaluated by the engine; nothing is executed.
"""

from __future__ import annotations

import asyncio
import json
from dataclasses import dataclass, field

from pydantic import ValidationError

from app.agents.llm_port import LLMPort, ProviderUnavailable
from app.agents.strategist import SYSTEM, Proposal
from app.agents.structured import ask
from app.domain.actions import NoAction, PlanSource, RecoveryPlan
from app.domain.incident import Incident
from app.domain.results import ShipmentStatus
from app.domain.world import World
from app.recovery.greedy import greedy_plan
from app.recovery.ports import EnginePort
from app.recovery.scoring import Evaluated, make_plan, rank, signature
from app.recovery.search import search_plans
from app.recovery.tools import Toolbox

TOP_K = 5
MAX_ROUNDS = 2

GUIDED_SYSTEM = SYSTEM + (
    " You are given the best plans a search already evaluated, with the engine's results. Propose "
    "up to 3 different plans that are not in that list. In each rationale, name the problem or "
    "constraint the plan targets. Check every onward leg of moved cargo."
)


@dataclass
class GuidedResult:
    ranked: list[Evaluated]
    deterministic_best: Evaluated
    ai_plans: list[Evaluated] = field(default_factory=list)
    rounds: int = 0
    evaluations: int = 0
    degraded: str | None = None

    @property
    def best(self) -> Evaluated:
        return self.ranked[0]


def describe(item: Evaluated) -> dict:
    """What the model may see about one evaluated plan."""
    result = item.result
    return {
        "actions": [a.model_dump(mode="json") for a in item.plan.actions],
        "feasible": result.feasible,
        "violations": [v.message for v in result.violations],
        "cost_eur": result.metrics.objective_eur,
        "critical_breaches": result.metrics.critical_breaches,
        "problems": [
            o.model_dump(
                mode="json",
                include={"shipment_id", "status", "late_min", "missed_connection_leg_id"},
            )
            for o in result.shipment_outcomes
            if o.status != ShipmentStatus.DELIVERED_ON_TIME
        ],
    }


async def guided_recovery(
    engine: EnginePort,
    world: World,
    incident: Incident,
    llm: LLMPort | None,
    *,
    search_budget: int = 100,
    round_budget: int = 50,
    top_k: int = TOP_K,
    max_rounds: int = MAX_ROUNDS,
) -> GuidedResult:
    base = await asyncio.to_thread(engine.impact, world, incident)
    pool = [
        Evaluated(
            RecoveryPlan(id=base.plan_id, source=PlanSource.NO_ACTION, actions=(NoAction(),)), base
        )
    ]
    greedy = await asyncio.to_thread(greedy_plan, engine, world, incident)
    found, used = await asyncio.to_thread(search_plans, engine, world, incident, search_budget)
    pool += ([greedy] if greedy else []) + found
    out = GuidedResult(rank(pool), rank(pool)[0], evaluations=1 + bool(greedy) + used)
    if llm is None:
        out.degraded = "NO_LLM"
        return out

    tools = Toolbox(engine, world, incident)
    seen = {signature(i.plan.actions) for i in pool}
    for _ in range(max_rounds):
        top = rank(pool)[:top_k]
        context = tools.context(base) | {
            "drivers": [d.model_dump(mode="json") for d in world.drivers],
            "best_known_plans": [describe(i) for i in top],
            "your_previous_plans": [describe(i) for i in out.ai_plans[-3:]],
        }
        try:
            reply = await ask(llm, GUIDED_SYSTEM, json.dumps(context, sort_keys=True), Proposal)
        except ProviderUnavailable as exc:
            out.degraded = exc.kind.value
            break
        out.rounds += 1
        fresh: list[Evaluated] = []
        for idea in reply.plans:
            key = signature(idea.actions)
            if key in seen:
                continue
            try:
                plan = make_plan(PlanSource.LLM, idea.actions, idea.rationale)
            except ValidationError:
                continue
            seen.add(key)
            fresh.append(Evaluated(plan, await asyncio.to_thread(tools.simulate_plan, plan)))
        out.evaluations += len(fresh)
        if not fresh:
            break
        out.ai_plans += fresh
        pool += fresh
        # one warm-started beam round: extend the AI's plans, including infeasible ones
        extended, used = await asyncio.to_thread(
            search_plans,
            engine,
            world,
            incident,
            round_budget,
            depth=1,
            seeds=[i.plan.actions for i in fresh],
        )
        out.evaluations += used
        for item in extended:
            if signature(item.plan.actions) not in seen:
                seen.add(signature(item.plan.actions))
                pool.append(item)
        out.ranked = rank(pool)
        # another round only if an AI plan or its extension reached the top
        known = {i.plan.id for i in top}
        if all(i.plan.id in known for i in out.ranked[:top_k]):
            break
    out.ranked = rank(pool)
    return out
