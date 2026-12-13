"""AI-09 harness (bench/ai09.py) offline: FakeLLM only, no key, no request.

Checks that the harness implements docs/ai/AI-09-protocol.md as registered and leaves AI-08's
conditions untouched."""

from __future__ import annotations

import json
import sys

import pytest

from app.agents.budget import BudgetedLLM, DailyLimit
from app.agents.fake_llm import FakeLLM
from app.agents.strategist_v2 import MENU_LIMIT, Selection
from app.config import REPO_ROOT
from app.platform import llm_sources as src

sys.path.insert(0, str(REPO_ROOT / "bench"))

import ai09
import matrix

PICK = json.dumps({"plans": [{"ids": ["M1", "M2"], "rationale": "t"}]})


def llm(*replies, daily=None):
    inner = BudgetedLLM(FakeLLM(*replies), max_calls=ai09.MAX_CALLS, daily=daily)
    return src.TrackedLLM(inner, src.RECORDED, Selection, purpose="benchmark")


def test_registered_conditions_and_ai08_untouched():
    protocol = (REPO_ROOT / "docs/ai/AI-09-protocol.md").read_text()
    assert ai09.MODEL in protocol and "838180c7fcaa0ca6" in protocol
    assert (ai09.BUDGET, ai09.REPEATS, ai09.SHARE, ai09.MAX_CALLS, MENU_LIMIT) == (
        100,
        3,
        0.9,
        2,
        40,
    )
    assert matrix.case_hash() == "838180c7fcaa0ca6"  # same held-out cases as AI-08
    assert matrix.AI_RESERVE == 20  # AI-08's split (D-88) unchanged


def test_the_strategist_is_the_registered_one():
    """Changing strategist_v2.py after registration needs a new protocol (AI-09b)."""
    assert ai09.strategist_sha() == ai09.STRATEGIST_SHA256


def test_one_run_matches_the_control_to_the_ai_arms_evaluations():
    row = ai09.one_run("v2_repair_75", llm(PICK, PICK), "fake")
    assert row["degraded"] is None and row["requests"] == 2
    assert row["ai_evaluations"] > ai09.BUDGET  # search + menu + AI plans, all counted
    assert row["control_evaluations"] >= row["ai_evaluations"] - 5  # budget = AI total
    assert row["ai_not_worse"] == (
        (row["ai_breaches"], row["ai_eur"]) <= (row["control_breaches"], row["control_eur"])
    )
    assert row["replies"] == [PICK, PICK]


def test_budget_refusal_is_not_a_result_and_makes_the_gate_incomplete():
    row = ai09.one_run("v2_repair_75", llm(PICK, daily=DailyLimit(0)), "fake")
    assert row["degraded"] == "BUDGET_EXHAUSTED" and row["requests"] == 0
    result = ai09.gate({"v2_repair_75": {"runs": [row]}})
    assert result["valid_runs"] == 0 and not result["passed"]


def test_a_rejected_reply_is_an_answer_so_the_run_is_valid():
    row = ai09.one_run("v2_repair_75", llm("not json", "still not json"), "fake")
    assert row["failure"] == "INVALID_OUTPUT" and row["degraded"] is None
    assert row["plans_proposed"] == 0


def test_menu_coverage_is_deterministic_and_computed_without_a_model():
    cov = ai09.menu_coverage("v2_repair_75")
    assert cov["covered"] is True and cov["best_known_eur"] == 65 and cov["menu_size"] <= MENU_LIMIT


def test_combine_needs_identical_conditions_and_all_runs(tmp_path):
    row = ai09.one_run("v2_repair_75", llm(PICK, PICK), "fake")
    meta = ai09.meta("fake", ("v2_repair_75",))
    case = {"menu_coverage": {}, "runs": [row]}
    a, b = tmp_path / "a.json", tmp_path / "b.json"
    a.write_text(json.dumps({"meta": meta, "cases": {"v2_repair_75": case}}))
    b.write_text(json.dumps({"meta": {**meta, "budget": 50}, "cases": {}}))
    out = ai09.combine([str(a)])
    assert not out["complete"] and not out["gate"]["passed"]
    assert out["missing_valid_runs"]["v2_repair_75"] == 2
    with pytest.raises(SystemExit):
        ai09.combine([str(a), str(b)])


def test_live_runs_refuse_without_the_registered_setup(monkeypatch):
    from app.config import Settings

    monkeypatch.setattr("app.config.get_settings", lambda: Settings(_env_file=None))
    with pytest.raises(SystemExit, match="TRACE_LLM_ENABLED"):
        ai09.live_factory()
    other = Settings(
        _env_file=None,
        trace_llm_enabled=True,
        gemini_api_key="test-only-not-a-key",
        gemini_model="another-model",
    )
    monkeypatch.setattr("app.config.get_settings", lambda: other)
    with pytest.raises(SystemExit, match="registered model"):
        ai09.live_factory()
