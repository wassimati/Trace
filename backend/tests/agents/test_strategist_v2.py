"""strategist/2 offline (D-92): menu of engine-evaluated actions, evidence, menu-id choices,
engine feedback and refinement. FakeLLM only: no key, no network, no live request.
Uses the real deterministic engine so menu coverage is checked against real arithmetic."""

from __future__ import annotations

import asyncio
import json
from pathlib import Path

from app.agents import strategist_v2 as s2
from app.agents.budget import BudgetedLLM
from app.agents.fake_llm import FakeLLM
from app.domain.actions import RecoveryPlan
from app.domain.incident import VehicleBreakdownIncident
from app.domain.world import World
from app.engine.simulator import DeterministicEngine
from app.recovery.tools import Toolbox

DATA = Path(__file__).resolve().parents[2] / "app/data"
WORLD = World.model_validate_json((DATA / "worlds/demo_mini.json").read_text(encoding="utf-8"))
INCIDENT = VehicleBreakdownIncident.model_validate_json(
    (DATA / "scenarios/incident_t07_breakdown.json").read_text(encoding="utf-8")
)
COMPOUND = RecoveryPlan.model_validate_json(
    (DATA / "scenarios/plan_compound.json").read_text(encoding="utf-8")
)


def setup():
    engine = DeterministicEngine()
    tools = Toolbox(engine, WORLD, INCIDENT)
    return tools, engine.impact(WORLD, INCIDENT)


def ids_of(menu, actions):
    by_action = {json.dumps(m.effect["action"], sort_keys=True): m.id for m in menu}
    return [by_action[json.dumps(a.model_dump(mode="json"), sort_keys=True)] for a in actions]


def choose(*plans):
    return json.dumps({"plans": [{"ids": list(p), "rationale": "test"} for p in plans]})


def test_the_menu_covers_the_known_optimum_and_is_bounded():
    tools, base = setup()
    menu = s2.build_menu(tools, base)
    assert 0 < len(menu) <= s2.MENU_LIMIT
    assert len(ids_of(menu, COMPOUND.actions)) == len(COMPOUND.actions)  # every optimum action
    for m in menu:  # each effect is an engine result, not a guess
        assert {"workable", "cost_change_eur", "late_change", "missed_change"} <= set(m.effect)


def test_choosing_menu_ids_yields_engine_evaluated_plans():
    tools, base = setup()
    menu = s2.build_menu(tools, base)
    best = ids_of(menu, COMPOUND.actions)
    llm = BudgetedLLM(FakeLLM(choose(best, ["M999"])), max_calls=1)
    out = asyncio.run(s2.propose(llm, tools, base, rounds=1))
    assert len(out) == 1  # the plan of only unknown ids was dropped, never guessed
    assert out[0].result.feasible
    assert out[0].result.metrics.objective_eur == 65  # same as the compound plan, by the engine


def test_feedback_reaches_the_model_and_the_call_cap_holds():
    tools, base = setup()
    menu = s2.build_menu(tools, base)
    expensive = [m.id for m in menu if m.effect["workable"]][:1]
    fake = FakeLLM(choose(expensive), choose(ids_of(menu, COMPOUND.actions)))
    out = asyncio.run(s2.propose(BudgetedLLM(fake, max_calls=2), tools, base, 1660.0))
    assert len(fake.prompts) == 2
    assert "Engine results of your plans" in fake.prompts[1]
    assert "best_cost_found_so_far_eur" in fake.prompts[0]
    assert min(e.result.metrics.objective_eur for e in out if e.result.feasible) == 65
    # with a cap of one call the refinement is skipped and round one is kept
    fake = FakeLLM(choose(expensive), choose(expensive))
    out = asyncio.run(s2.propose(BudgetedLLM(fake, max_calls=1), tools, base))
    assert len(fake.prompts) == 1 and len(out) == 1


def test_the_prompt_carries_evidence_but_no_customer_data():
    tools, base = setup()
    fake = FakeLLM(choose(["M1"]))
    asyncio.run(s2.propose(BudgetedLLM(fake, max_calls=1), tools, base, rounds=1))
    prompt = json.loads(fake.prompts[0])
    assert prompt["evidence"]["without_action"]["problems"]
    assert prompt["evidence"]["bottleneck_legs"]
    assert "customer" not in fake.prompts[0]
