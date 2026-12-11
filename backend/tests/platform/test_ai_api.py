"""AI and explanation endpoints (AI-10, AI-11, AI-12, AI-14) through the real app, PostgreSQL (RLS,
app role) and the worker. No model is called (LLM disabled in tests): rules read the text and the
engine computes every figure. Expected values come from the analysis the worker stored, never
from a second engine run in the test. Skipped unless TRACE_TEST_PG_ADMIN_URL is set.
"""

from __future__ import annotations

import os

import pytest

if not os.environ.get("TRACE_TEST_PG_ADMIN_URL"):
    pytest.skip("needs TRACE_TEST_PG_ADMIN_URL (PostgreSQL)", allow_module_level=True)
pytest.importorskip("sqlalchemy", reason="needs: uv sync --group platform")

from sqlalchemy import text
from sqlalchemy.exc import ProgrammingError

from app.agents.llm_port import ProviderUnavailable
from app.platform.llm_quota import PgDailyLimit
from tests.platform.test_analyses import analyse, demo, report, url, work  # noqa: F401  (fixture)


@pytest.fixture()
def done(client, demo, engines):  # noqa: F811  (demo: the imported fixture)
    """A succeeded recover analysis of the demo T-07 breakdown."""
    a, cookies = demo["tenant"], demo["cookies"]
    created = analyse(
        client, a, cookies, demo["incident"]["incident_uuid"], demo["hash"], "ai-an-00001"
    )
    assert created.status_code == 202, created.text
    assert work(engines) == [True]
    view = client.get(url(a, "analyses", created.json()["analysis_id"]), headers=cookies).json()
    assert view["job"]["status"] == "succeeded"
    by_plan = {s["plan_id"]: s for s in view["scenarios"]}
    rec = view["recommended_plan_id"]
    other = next(p for p, s in by_plan.items() if p != rec and s["feasible"])
    return {
        **demo,
        "view": view,
        "aid": view["analysis_id"],
        "rec": rec,
        "other": other,
        "by_plan": by_plan,
    }


def get(client, d, *path):
    return client.get(url(d["tenant"], "analyses", d["aid"], *path), headers=d["cookies"])


def test_why_not_compares_the_stored_plans_and_cites_them(client, done):
    r = get(client, done, "why-not", done["other"])
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["chosen_plan_id"] == done["rec"] and body["alternative_plan_id"] == done["other"]
    deltas = {d["metric"]: d for d in body["deltas"]}
    stored = done["by_plan"]
    assert (
        deltas["objective_minor"]["chosen"]
        == stored[done["rec"]]["metrics"]["objective"]["amount_minor"]
    )
    assert (
        deltas["objective_minor"]["alternative"]
        == stored[done["other"]]["metrics"]["objective"]["amount_minor"]
    )
    assert body["grounded"] is True and body["decisive_differences"]
    cited = {e.split("/")[0] for e in body["evidence_ids"]}
    assert {stored[done["rec"]]["scenario_id"], stored[done["other"]]["scenario_id"]} <= cited
    assert body["provenance"] == {
        "origin": "ENGINE",
        "snapshot_hash": done["hash"],
        "engine_version": done["view"]["job"]["result"]["provenance"]["engine_version"],
    }

    same = get(client, done, "why-not", done["rec"])
    assert same.status_code == 422 and same.json()["error"]["code"] == "SAME_PLAN"
    assert get(client, done, "why-not", "P-NOT-THERE").status_code == 404


def test_attribution_has_one_contribution_per_action(client, done):
    r = get(client, done, "attribution", done["rec"])
    assert r.status_code == 200, r.text
    body = r.json()
    detail = client.get(
        url(
            done["tenant"],
            "analyses",
            done["aid"],
            "scenarios",
            done["by_plan"][done["rec"]]["scenario_id"],
        ),
        headers=done["cookies"],
    ).json()
    assert [c["action_index"] for c in body["contributions"]] == list(
        range(len(detail["plan"]["actions"]))
    )
    assert body["plan_id"] == done["rec"] and body["method"] == "leave-one-out"
    assert body["provenance"]["snapshot_hash"] == done["hash"]
    infeasible = [p for p, s in done["by_plan"].items() if not s["feasible"]]
    if infeasible:
        bad = get(client, done, "attribution", infeasible[0])
        assert bad.status_code == 422 and bad.json()["error"]["code"] == "PLAN_INFEASIBLE"


def test_a_tampered_stored_result_is_never_explained(client, done, engines):
    """The endpoints re-evaluate: if storage no longer matches the engine, they refuse (409)."""
    _, migrator = engines
    with migrator.begin() as c:
        c.execute(
            text(
                "UPDATE analysis_scenarios SET metrics = jsonb_set(metrics,"
                " '{objective,amount_minor}', to_jsonb(1)) WHERE plan_id = :p"
            ),
            {"p": done["other"]},
        )
    r = get(client, done, "why-not", done["other"])
    assert r.status_code == 409 and r.json()["error"]["code"] == "EVALUATION_CHANGED"


def test_my_plan_is_evaluated_read_only(client, done, engines):
    rec_detail = client.get(
        url(
            done["tenant"],
            "analyses",
            done["aid"],
            "scenarios",
            done["by_plan"][done["rec"]]["scenario_id"],
        ),
        headers=done["cookies"],
    ).json()
    mine = url(done["tenant"], "analyses", done["aid"], "my-plan")
    body = {"id": "P-ANY", "source": "OPERATOR", "actions": rec_detail["plan"]["actions"]}
    r = client.post(mine, json=body, headers=done["cookies"])
    assert r.status_code == 200, r.text
    # same actions as the recommendation: its stored scenario comes back unchanged
    assert r.json()["summary"]["plan_id"] == done["rec"]
    assert r.json()["summary"]["metrics"]["objective_eur"] * 100 == pytest.approx(
        done["by_plan"][done["rec"]]["metrics"]["objective"]["amount_minor"]
    )

    # the broken truck itself cannot take its own leg: infeasible, with the engine's reason
    leg = (
        rec_detail["plan"]["actions"][0].get("leg_ids", ["L-12"])[0]
        if rec_detail["plan"]["actions"]
        else "L-12"
    )
    bad = {
        "id": "P-X",
        "source": "OPERATOR",
        "actions": [
            {"type": "REASSIGN_LEGS", "leg_ids": [leg], "vehicle_id": "T-07", "driver_id": "D-03"}
        ],
    }
    r = client.post(mine, json=bad, headers=done["cookies"])
    assert r.status_code == 200, r.text
    out = r.json()["summary"]
    assert out["source"] == "OPERATOR" and out["feasible"] is False and out["rejection_reason"]

    with engines[1].connect() as c:  # nothing was stored
        n = c.execute(
            text("SELECT count(*) FROM analysis_scenarios WHERE source = 'OPERATOR'")
        ).scalar_one()
    assert n == 0


def test_intake_reads_text_into_a_draft_or_asks(client, done):
    a, cookies, doc = done["tenant"], done["cookies"], done["doc"]
    intake = url(a, "incidents:intake")
    r = client.post(
        intake,
        json={
            "text": "Truck T-07 broke down at 08:20, repair about 90 minutes",
            "snapshot_id": doc["snapshot_id"],
        },
        headers=cookies,
    )
    assert r.status_code == 200, r.text
    d = r.json()
    assert (d["kind"], d["subject_id"], d["at_min"]) == ("VEHICLE_BREAKDOWN", "T-07", 500)
    assert d["proposed_by"] == "HUMAN"  # rules read it: no model in tests
    reported = report(client, a, cookies, d, key="ai-intake-0001")
    assert reported.status_code == 201, reported.text

    vague = client.post(
        intake,
        json={"text": "a truck has a problem", "snapshot_id": doc["snapshot_id"]},
        headers=cookies,
    )
    assert vague.status_code == 422
    err = vague.json()["error"]
    assert err["code"] == "CLARIFICATION_NEEDED" and err["details"]["question"]
    assert err["details"]["missing_fields"]

    wrong = client.post(
        intake, json={"text": "T-07 down at 08:20", "snapshot_id": "other"}, headers=cookies
    )
    assert wrong.status_code == 422 and wrong.json()["error"]["code"] == "UNKNOWN_SNAPSHOT"


def test_copilot_answers_with_engine_results_and_never_applies(client, done):
    msg = url(done["tenant"], "copilot/messages")
    r = client.post(
        msg,
        json={"analysis_id": done["aid"], "text": "What if the repair takes 30 minutes?"},
        headers=done["cookies"],
    )
    assert r.status_code == 200, r.text
    body = r.json()
    assert "With a repair of 30 minutes" in body["text"] and body["evidence_ids"]
    assert body["proposed_what_if"]["kind"] == "what_if_repair"
    assert body["proposed_what_if"]["applied"] is False
    assert body["proposed_what_if"]["read_by"] == "rules"

    off = client.post(
        msg, json={"analysis_id": done["aid"], "text": "tell me a joke"}, headers=done["cookies"]
    )
    assert off.status_code == 200 and off.json()["proposed_what_if"] is None


def test_other_tenant_and_permissions(client, done, tenants, member):
    _, b = tenants
    stranger = member(b)
    assert (
        client.get(
            url(done["tenant"], "analyses", done["aid"], "why-not", done["other"]), headers=stranger
        ).status_code
        == 404
    )
    assert (
        client.get(
            url(b, "analyses", done["aid"], "why-not", done["other"]), headers=stranger
        ).status_code
        == 404
    )
    reader = member(done["tenant"], ["analysis:read"])
    r = client.post(
        url(done["tenant"], "analyses", done["aid"], "my-plan"),
        json={"id": "P-Y", "source": "OPERATOR", "actions": []},
        headers=reader,
    )
    assert r.status_code == 403


def test_llm_daily_quota_is_global_atomic_and_reachable_only_through_its_function(engines):
    app_engine, _ = engines
    PgDailyLimit(2, app_engine).take()
    PgDailyLimit(2, app_engine).take()
    with pytest.raises(ProviderUnavailable):
        PgDailyLimit(2, app_engine).take()  # same day, shared across instances
    with pytest.raises(ProviderUnavailable):
        PgDailyLimit(0, app_engine).take()  # 0 = no calls
    with pytest.raises(ProgrammingError), app_engine.connect() as c:
        c.execute(text("SELECT * FROM llm_daily_usage")).all()  # no grant for the app role
