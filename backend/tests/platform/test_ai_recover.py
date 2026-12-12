"""AI-assisted recover analysis (D-91) through the real app, PostgreSQL (RLS, app role) and the
worker loop, with a scripted provider (FakeLLM in place of Gemini: no key, no network).

What must hold: the AI only *adds* engine-evaluated candidates (the deterministic candidates are
identical to a deterministic analysis), ranking is the deterministic rank, every AI scenario is
labelled LLM, the result says who produced it, requests come from the shared daily budget, a
fallback is never labelled live, and the stored model outputs replay to the same result.
Skipped unless TRACE_TEST_PG_ADMIN_URL is set.
"""

from __future__ import annotations

import json
import os

import pytest

if not os.environ.get("TRACE_TEST_PG_ADMIN_URL"):
    pytest.skip("needs TRACE_TEST_PG_ADMIN_URL (PostgreSQL)", allow_module_level=True)
pytest.importorskip("sqlalchemy", reason="needs: uv sync --group platform")

from uuid import UUID

from app.config import get_settings
from tests.platform.test_analyses import analyse, demo, url, work  # noqa: F401  (fixture)

TRANSFER = {
    "type": "TRANSFER_SHIPMENT",
    "shipment_id": "SH-21",
    "from_leg": "L-12",
    "to_leg": "L-14",
}
REASSIGN = {"type": "REASSIGN_LEGS", "leg_ids": ["L-12"], "vehicle_id": "T-05", "driver_id": "D-03"}
HOLD_10 = {"type": "HOLD_DEPARTURE", "leg_id": "L-30", "minutes": 10}
HOLD_60 = {"type": "HOLD_DEPARTURE", "leg_id": "L-30", "minutes": 60}
PROPOSAL = json.dumps(
    {
        "plans": [
            {"actions": [TRANSFER, REASSIGN, HOLD_10], "rationale": "move SH-21, keep L-12"},
            {"actions": [HOLD_60], "rationale": "wait for the truck"},
        ]
    }
)


@pytest.fixture()
def ai(make_client, monkeypatch):
    """(client, fake provider) with live AI 'enabled'; the in-process worker sees the same
    settings (the handler reads app.config.get_settings)."""
    import app.config
    from app.agents import gemini_adapter
    from app.agents.fake_llm import FakeLLM

    state = {"fake": FakeLLM()}
    monkeypatch.setattr(gemini_adapter, "GeminiAdapter", lambda api_key, model: state["fake"])

    def build(*replies, daily=20, enabled=True, **over):
        state["fake"] = FakeLLM(*replies)
        values = {"trace_daily_llm_call_limit": daily, "trace_max_llm_calls": 2, **over}
        if enabled:
            values |= {
                "trace_llm_enabled": True,
                "gemini_api_key": "test-only-not-a-key",
                "gemini_model": "fake-model",
            }
        c = make_client(**values)
        settings = c.app.dependency_overrides[get_settings]()
        monkeypatch.setattr(app.config, "get_settings", lambda: settings)
        return c, state["fake"]

    return build


def run(c, d, key, engines, mode="ai_assisted"):
    made = analyse(
        c, d["tenant"], d["cookies"], d["incident"]["incident_uuid"], d["hash"], key, mode=mode
    )
    assert made.status_code == 202, made.text
    assert made.json()["mode"] == mode
    assert work(engines) == [True]
    view = c.get(url(d["tenant"], "analyses", made.json()["analysis_id"]), headers=d["cookies"])
    view = view.json()
    assert view["job"]["status"] == "succeeded", view["job"]
    return view


def used_today(engines) -> int:
    from app.platform.llm_budget import used_today as used

    return used(engines[0])


def test_ai_adds_engine_evaluated_candidates_and_labels_them(ai, demo, engines):  # noqa: F811
    c, fake = ai(PROPOSAL)
    before = used_today(engines)
    det = run(c, demo, "an-det-000001", engines, mode="deterministic")
    view = run(c, demo, "an-ai-0000001", engines)

    assert len(fake.prompts) == 1  # one request: a feasible AI plan needs no revision
    assert used_today(engines) - before == 1  # spent from the shared PostgreSQL budget
    result = view["job"]["result"]
    assert result["ai"]["source"] == "live_model" and result["ai"]["requests"] == 1
    assert result["ai"]["plans_proposed"] == 2
    assert result["search"]["strategy"].endswith("+llm:strategist/1")
    assert view["mode"] == "ai_assisted" and det["mode"] == "deterministic"
    assert det["job"]["result"].get("ai") is None

    llm = [s for s in view["scenarios"] if s["source"] == "LLM"]
    assert len(llm) == 2 and sorted(result["ai"]["ai_plan_ids"]) == sorted(
        s["plan_id"] for s in llm
    )
    # the AI only adds: the deterministic candidates are exactly those of a deterministic run
    same = [
        (s["plan_id"], s["metrics"], s["source"]) for s in view["scenarios"] if s["source"] != "LLM"
    ]
    assert same == [(s["plan_id"], s["metrics"], s["source"]) for s in det["scenarios"]]
    # one ranking over all candidates: the recommended plan is the best (breaches, objective)
    feasible = [s for s in view["scenarios"] if s["feasible"]]
    best = min(
        feasible,
        key=lambda s: (
            s["metrics"]["critical_breaches"],
            s["metrics"]["objective"]["amount_minor"],
        ),
    )
    rec = next(s for s in view["scenarios"] if s["plan_id"] == view["recommended_plan_id"])
    assert (rec["metrics"]["critical_breaches"], rec["metrics"]["objective"]["amount_minor"]) == (
        best["metrics"]["critical_breaches"],
        best["metrics"]["objective"]["amount_minor"],
    )
    assert result["ai"]["effect"] in {"ai_better", "ai_tie", "ai_worse", "no_feasible_ai_plan"}
    assert result["replay"]["llm_outputs"][0]["prompt_version"] == "strategist/1"
    assert result["replay"]["llm_outputs"][0]["raw_text"] == PROPOSAL


def test_stored_ai_outputs_replay_to_the_same_analysis(ai, demo, engines):  # noqa: F811
    from app.platform.replay import replay_analysis

    c, fake = ai(PROPOSAL)
    view = run(c, demo, "an-ai-replay1", engines)
    out = replay_analysis(engines[0], UUID(str(demo["tenant"])), UUID(view["analysis_id"]))
    assert out.outcome.status == "IDENTICAL", out.outcome
    assert len(fake.prompts) == 1  # the replay contacted no provider


def test_without_budget_the_analysis_falls_back_and_says_so(ai, demo, engines):  # noqa: F811
    c, fake = ai(PROPOSAL, daily=0)
    view = run(c, demo, "an-ai-nobudget", engines)
    ai_ = view["job"]["result"]["ai"]
    assert ai_["source"] == "rules_after_model_failure" and ai_["failure"] == "BUDGET_EXHAUSTED"
    assert ai_["requests"] == 0 and fake.prompts == []  # the provider was never contacted
    assert not [s for s in view["scenarios"] if s["source"] == "LLM"]
    assert view["recommended_plan_id"]  # the deterministic recommendation still stands


def test_without_a_model_the_mode_is_honest(ai, demo, engines):  # noqa: F811
    c, _ = ai(enabled=False)
    view = run(c, demo, "an-ai-nomodel", engines)
    assert view["job"]["result"]["ai"]["source"] == "rules"
    assert view["job"]["result"]["ai"]["model"] is None


def test_invalid_model_output_is_rejected_not_used(ai, demo, engines):  # noqa: F811
    c, fake = ai("not json", '{"plans": []}')
    before = used_today(engines)  # the test database is shared by this module's tests
    view = run(c, demo, "an-ai-invalid", engines)
    ai_ = view["job"]["result"]["ai"]
    assert ai_["source"] == "model_output_rejected" and ai_["failure"] == "INVALID_OUTPUT"
    assert len(fake.prompts) == 2 and used_today(engines) - before == 2  # retry counted too
    assert not [s for s in view["scenarios"] if s["source"] == "LLM"]


def test_ai_mode_only_for_recover_and_isolated(ai, demo, engines, tenants, member):  # noqa: F811
    c, _ = ai(PROPOSAL)
    bad = c.post(
        url(demo["tenant"], "analyses"),
        json={
            "kind": "n1_scan",
            "snapshot_hash": demo["hash"],
            "idempotency_key": "an-ai-n1-0001",
            "mode": "ai_assisted",
        },
        headers=demo["cookies"],
    )
    assert bad.status_code == 422
    view = run(c, demo, "an-ai-iso-001", engines)
    _, b = tenants
    stranger = member(b)
    assert (
        c.get(url(demo["tenant"], "analyses", view["analysis_id"]), headers=stranger).status_code
        == 404
    )
    assert c.get(url(b, "analyses", view["analysis_id"]), headers=stranger).status_code == 404


def test_an_ai_plan_can_be_explained_and_approved_like_any_plan(ai, demo, engines, member):  # noqa: F811
    c, _ = ai(PROPOSAL)
    approver = member(demo["tenant"], approval_limit_minor=1_000_000)
    view = run(c, demo, "an-ai-approve1", engines)
    ai_plan = next(s for s in view["scenarios"] if s["source"] == "LLM" and s["feasible"])
    why = c.get(
        url(demo["tenant"], "analyses", view["analysis_id"], "attribution", ai_plan["plan_id"]),
        headers=demo["cookies"],
    )
    assert why.status_code == 200, why.text
    approved = c.post(
        url(demo["tenant"], "decisions"),
        json={
            "analysis_id": view["analysis_id"],
            "plan_id": ai_plan["plan_id"],
            "base_snapshot_hash": demo["hash"],
            "expected_objective": ai_plan["metrics"]["objective"],
            "comment": "operator approves the AI plan after reading the engine result",
            "idempotency_key": "dec-ai-000001",
        },
        headers=approver,
    )
    # approval stays a human decision with the usual checks (limit, freshness, exact plan)
    assert approved.status_code == 201, approved.text
    assert approved.json()["plan_id"] == ai_plan["plan_id"]


def test_strategist_2_is_opt_in_versioned_and_replays(ai, demo, engines):  # noqa: F811
    from app.platform.replay import replay_analysis

    pick = json.dumps({"plans": [{"ids": ["M1", "M2"], "rationale": "menu choice"}]})
    c, fake = ai(pick, pick, trace_ai_strategist="strategist/2")
    view = run(c, demo, "an-ai-v2-0001", engines)
    result = view["job"]["result"]
    assert result["ai"]["prompt_version"] == "strategist/2"
    assert result["search"]["strategy"].endswith("+llm:strategist/2")
    assert len(fake.prompts) == 2  # choice + one refinement with engine feedback
    assert "Engine results of your plans" in fake.prompts[1]
    assert [o["prompt_version"] for o in result["replay"]["llm_outputs"]] == ["strategist/2"] * 2
    out = replay_analysis(engines[0], UUID(str(demo["tenant"])), UUID(view["analysis_id"]))
    assert out.outcome.status == "IDENTICAL", out.outcome
    assert len(fake.prompts) == 2
