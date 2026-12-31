"""AI-06: the benchmark stores what the model saw and proposed."""

from __future__ import annotations

import asyncio
import json
import sys

from app.agents.budget import BudgetedLLM
from app.agents.fake_llm import FakeLLM
from app.config import REPO_ROOT

sys.path.insert(0, str(REPO_ROOT / "bench"))

import forensics
import run

REPLY = json.dumps(
    {"plans": [{"actions": [{"type": "HOLD_DEPARTURE", "leg_id": "L-30", "minutes": 15}]}]}
)


def test_hybrid_row_stores_prompt_reply_and_plans():
    _, world, incident = run.cases()[0]
    entry = asyncio.run(
        run.hybrid_row(run.DeterministicEngine(), world, incident, BudgetedLLM(FakeLLM(REPLY)))
    )
    assert entry["calls"][0]["reply"] == REPLY
    assert "L-30" in entry["calls"][0]["prompt"]
    assert entry["plans"][0]["plan"]["actions"][0]["leg_id"] == "L-30"
    report = {"cases": {"demo": {"llm": entry}}}
    assert forensics.plan_groups(report)[0][1] == ["demo"]


def test_driver_shift_cases_send_the_same_prompt_as_the_demo():
    """Documents a known gap: driver shifts are not in the model's context."""
    same = next(g for g in forensics.prompt_groups() if "demo" in g)
    assert {"short_driver_shift", "heldout_d02_short"} <= set(same)


def test_intake_score_is_labelled_rule_based():
    assert {v["parser"] for v in run.intake_report().values()} == {"rule_based"}
