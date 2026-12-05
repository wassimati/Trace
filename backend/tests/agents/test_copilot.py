"""AI-11 and AI-14: operator plans and questions. Real engine; FakeLLM only."""

from __future__ import annotations

import asyncio
import json

import pytest

from app.agents.budget import BudgetedLLM
from app.agents.copilot import answer
from app.agents.fake_llm import FakeLLM
from app.config import REPO_ROOT
from app.domain.actions import HoldDeparture, PlanSource, ReassignLegs
from app.domain.incident import VehicleBreakdownIncident
from app.domain.world import World
from app.engine.simulator import DeterministicEngine
from app.recovery.my_plan import evaluate_my_plan
from app.recovery.search import search_plans

DATA = REPO_ROOT / "backend/app/data"


@pytest.fixture(scope="module")
def demo():
    world = World.model_validate_json((DATA / "worlds/demo_mini.json").read_text())
    incident = VehicleBreakdownIncident.model_validate_json(
        (DATA / "scenarios/incident_t07_breakdown.json").read_text()
    )
    engine = DeterministicEngine()
    return engine, world, incident, search_plans(engine, world, incident)[0]


def ask(demo, question, llm=None):
    return asyncio.run(answer(*demo[:3], question, demo[3], llm))


def test_my_plan_is_evaluated_and_compared(demo):
    engine, world, incident, found = demo
    mine = evaluate_my_plan(
        engine, world, incident, [HoldDeparture(leg_id="L-30", minutes=25)], found
    )
    assert mine.item.plan.source == PlanSource.OPERATOR
    assert mine.comparison.chosen_plan_id == found[0].plan.id
    assert mine.comparison.grounded and not mine.already_evaluated


def test_my_plan_equal_to_the_recommendation_keeps_its_scenario(demo):
    engine, world, incident, found = demo
    mine = evaluate_my_plan(engine, world, incident, found[0].plan.actions[::-1], found)
    assert mine.already_evaluated
    assert mine.item.result.scenario_id == found[0].result.scenario_id


def test_my_plan_that_breaks_a_rule_returns_violations(demo):
    engine, world, incident, found = demo
    bad = [ReassignLegs(leg_ids=("L-12",), vehicle_id="T-05", driver_id="D-03")]
    mine = evaluate_my_plan(engine, world, incident, bad, found)
    assert not mine.item.result.feasible and mine.item.result.violations


@pytest.mark.parametrize(
    ("question", "kind"),
    [
        ("What if we hold L-30 for 10 minutes?", "what_if_actions"),
        ("Why not use T-05?", "what_if_actions"),
        ("What if the repair takes 180 minutes?", "what_if_repair"),
    ],
)
def test_rules_answer_without_a_model(demo, question, kind):
    got = ask(demo, question)
    assert (got.kind, got.parser) == (kind, "rules")
    assert got.grounded and got.statements and got.applied is False


def test_unknown_question_is_not_invented(demo):
    got = ask(demo, "Who should we blame?")
    assert got.kind == "unsupported" and not got.actions


def test_model_may_not_add_ids_the_operator_did_not_name(demo):
    reply = json.dumps(
        {
            "kind": "what_if_actions",
            "actions": [{"type": "HOLD_DEPARTURE", "leg_id": "L-30", "minutes": 15}],
        }
    )
    refused = ask(demo, "Can the clinic truck wait a bit?", BudgetedLLM(FakeLLM(reply)))
    assert refused.kind == "unsupported"
    accepted = ask(demo, "Could L-30 wait a quarter hour?", BudgetedLLM(FakeLLM(reply)))
    assert (accepted.kind, accepted.parser) == ("what_if_actions", "llm")


def test_model_failure_is_safe(demo):
    got = ask(demo, "Could L-30 wait?", BudgetedLLM(FakeLLM("junk", "junk")))
    assert got.kind == "unsupported" and got.applied is False
