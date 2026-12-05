"""AI-07: search-guided revision. FakeLLM only; the engine is real."""

from __future__ import annotations

import asyncio
import json

from app.agents.budget import BudgetedLLM
from app.agents.fake_llm import FakeLLM
from app.agents.guided import guided_recovery
from app.config import REPO_ROOT
from app.domain.actions import PlanSource
from app.domain.incident import VehicleBreakdownIncident
from app.domain.world import World
from app.engine.simulator import DeterministicEngine
from app.recovery.search import search_plans

DATA = REPO_ROOT / "backend/app/data"
TRANSFERS = [
    {"type": "TRANSFER_SHIPMENT", "shipment_id": s, "from_leg": "L-12", "to_leg": "L-14"}
    for s in ("SH-21", "SH-22", "SH-23")
]


def demo():
    world = World.model_validate_json((DATA / "worlds/demo_mini.json").read_text())
    incident = VehicleBreakdownIncident.model_validate_json(
        (DATA / "scenarios/incident_t07_breakdown.json").read_text()
    )
    return DeterministicEngine(), world, incident


def reply(*plans):
    return json.dumps({"plans": [{"actions": p} for p in plans]})


def run(llm, **kw):
    return asyncio.run(guided_recovery(*demo(), llm, **kw))


def test_nonsense_keeps_the_deterministic_recommendation():
    plain = run(None)
    broken = run(BudgetedLLM(FakeLLM("not json", "still not json")))
    assert broken.degraded == "INVALID_OUTPUT" and not broken.ai_plans
    assert broken.best == plain.best
    assert broken.deterministic_best == plain.deterministic_best


def test_provider_failure_keeps_the_deterministic_recommendation():
    assert run(BudgetedLLM(FakeLLM())).best == run(None).best


def test_beam_round_completes_an_ai_plan_that_misses_a_hold():
    result = run(BudgetedLLM(FakeLLM(reply(TRANSFERS), reply(TRANSFERS))), search_budget=1)
    ai = result.ai_plans[0]
    assert ai.result.metrics.objective_eur == 3075
    assert result.best.result.metrics.objective_eur <= 75
    assert result.best.plan.source == PlanSource.SEARCH
    assert any(getattr(a, "leg_id", None) == "L-30" for a in result.best.plan.actions)


def test_result_is_never_worse_than_deterministic_and_rounds_are_bounded():
    llm = FakeLLM(*[reply(TRANSFERS)] * 5)
    result = run(BudgetedLLM(llm))
    assert result.rounds <= 2 and len(llm.prompts) <= 2
    assert (
        result.best.result.metrics.objective_eur
        <= result.deterministic_best.result.metrics.objective_eur
    )


def test_prompt_shows_best_plans_and_drivers():
    llm = FakeLLM(reply(TRANSFERS))
    run(BudgetedLLM(llm))
    context = json.loads(llm.prompts[0])
    assert 0 < len(context["best_known_plans"]) <= 5 and context["drivers"]


def test_seeds_never_exceed_four_actions():
    engine, world, incident = demo()
    first = search_plans(engine, world, incident)[0]
    full = next(i.plan.actions for i in first if len(i.plan.actions) == 3)
    found, _ = search_plans(engine, world, incident, 50, depth=3, seeds=[full])
    assert all(len(i.plan.actions) <= 4 for i in found)
