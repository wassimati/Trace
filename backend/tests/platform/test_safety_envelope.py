"""Safety envelope as an analysis (RES-03 algorithm by Aya 2, platform wiring D-89) through the
real app, PostgreSQL (RLS, app role) and the worker loop, read back through GET /safety-envelope.

Not a golden test: the hand-checked envelope values live in tests/resilience (Aya 2). Here the
stored report must equal what `envelope.safety_envelope` returns for the same snapshot, incident
and plan, i.e. the platform stores and serves exactly the engine's report. Skipped unless
TRACE_TEST_PG_ADMIN_URL is set.
"""

from __future__ import annotations

import os

import pytest

if not os.environ.get("TRACE_TEST_PG_ADMIN_URL"):
    pytest.skip("needs TRACE_TEST_PG_ADMIN_URL (PostgreSQL)", allow_module_level=True)
pytest.importorskip("sqlalchemy", reason="needs: uv sync --group platform")

from uuid import UUID

from app.domain.v2.analysis import EnvelopeStatus, SafetyEnvelope
from app.engine.simulator import DeterministicEngine
from app.platform.analysis_context import load_context
from app.resilience.envelope import connections, safety_envelope
from tests.platform.test_ai_api import done  # noqa: F401  (fixture)
from tests.platform.test_analyses import demo, url, work  # noqa: F401  (fixture)


def envelope_request(d, key: str, **over):
    body = {
        "kind": "safety_envelope",
        "incident_uuid": d["incident"]["incident_uuid"],
        "snapshot_hash": d["hash"],
        "idempotency_key": key,
        "plan": {"analysis_id": d["aid"], "plan_id": d["rec"]},
    }
    return {k: v for k, v in {**body, **over}.items() if v is not ...}


def create(client, d, body, cookies=None):
    return client.post(url(d["tenant"], "analyses"), json=body, headers=cookies or d["cookies"])


def test_envelope_job_stores_and_serves_the_engine_report(client, done, engines):  # noqa: F811
    route = url(done["tenant"], "safety-envelope")
    assert client.get(route, headers=done["cookies"]).status_code == 404

    created = create(client, done, envelope_request(done, "env-0000001"))
    assert created.status_code == 202, created.text
    assert created.json()["kind"] == "safety_envelope"
    assert work(engines) == [True]
    job = client.get(
        url(done["tenant"], "analyses", created.json()["analysis_id"]), headers=done["cookies"]
    ).json()["job"]
    assert job["status"] == "succeeded", job
    assert job["result"]["schema"] == "analysis.safety_envelope/1"
    assert job["result"]["origin"] == "ENGINE"

    got = client.get(route, headers=done["cookies"])
    assert got.status_code == 200, got.text
    served = SafetyEnvelope.model_validate(got.json())
    assert served.model_dump(mode="json") == job["result"]["report"]
    assert served.plan_id == done["rec"]
    assert served.provenance.snapshot_hash == done["hash"]

    ctx = load_context(engines[0], UUID(str(done["tenant"])), UUID(done["aid"]))
    plan = ctx.evaluated(done["rec"]).plan
    direct = safety_envelope(
        ctx.snapshot,
        DeterministicEngine(),
        ctx.incident,
        plan,
        engine_version=served.provenance.engine_version,
    )
    assert served == direct
    # every connection exactly once, each with an explicit status
    pairs = [(c.source_leg_id, c.target_leg_id) for c in served.connections]
    assert sorted(pairs) == sorted(connections(ctx.world, plan))
    for row in served.connections:
        assert row.status in set(EnvelopeStatus)
        if row.status == EnvelopeStatus.NON_MONOTONE:
            # never a number for a non-monotone outcome, always the grid
            assert row.absorbable_delay_min is None and row.grid


def test_envelope_request_is_validated(client, done, engines, tenants, member):  # noqa: F811
    def code(r):
        return r.status_code, r.json()["error"]["code"]

    no_plan = create(client, done, envelope_request(done, "env-bad-0001", plan=...))
    assert no_plan.status_code == 422
    stray = create(
        client,
        done,
        {
            "kind": "recover",
            "incident_uuid": done["incident"]["incident_uuid"],
            "snapshot_hash": done["hash"],
            "idempotency_key": "env-bad-0002",
            "plan": {"analysis_id": done["aid"], "plan_id": done["rec"]},
        },
    )
    assert stray.status_code == 422
    unknown = create(
        client,
        done,
        envelope_request(done, "env-bad-0003", plan={"analysis_id": done["aid"], "plan_id": "P-X"}),
    )
    assert code(unknown) == (422, "UNKNOWN_PLAN")
    assert work(engines) == [False]  # nothing was queued

    # another tenant cannot name tenant A's analysis (RLS) nor read its envelope
    _, b = tenants
    stranger = member(b)
    theirs = client.post(
        url(b, "analyses"),
        json=envelope_request(done, "env-bad-0004"),
        headers=stranger,
    )
    assert theirs.status_code in (409, 422), theirs.text  # no active snapshot / unknown plan
    assert client.get(url(b, "safety-envelope"), headers=stranger).status_code == 404
    assert client.get(url(done["tenant"], "safety-envelope"), headers=stranger).status_code == 404


def test_envelope_request_is_idempotent(client, done):  # noqa: F811
    first = create(client, done, envelope_request(done, "env-idem-001"))
    again = create(client, done, envelope_request(done, "env-idem-001"))
    assert (first.status_code, again.status_code) == (202, 200)
    assert first.json()["analysis_id"] == again.json()["analysis_id"]
    other = create(
        client,
        done,
        envelope_request(
            done, "env-idem-001", plan={"analysis_id": done["aid"], "plan_id": done["other"]}
        ),
    )
    assert other.status_code == 409 and other.json()["error"]["code"] == "IDEMPOTENCY_CONFLICT"


def test_a_budget_too_small_fails_instead_of_a_partial_envelope(done, engines):  # noqa: F811
    """The API's smallest analysis budget (10) covers the demo plan, so the computation is
    called directly with a budget one below what the full envelope needs."""
    from app.jobs.analysis_reports import ReportInputs
    from app.jobs.handlers import PermanentError
    from app.resilience import jobs
    from app.resilience.n1 import CheckedEngine

    ctx = load_context(engines[0], UUID(str(done["tenant"])), UUID(done["aid"]))
    plan = ctx.evaluated(done["rec"]).plan
    counted = CheckedEngine(DeterministicEngine(), lambda: None)
    safety_envelope(ctx.snapshot, counted, ctx.incident, plan, engine_version="x")
    needed = counted.calls
    assert needed >= 1

    def inputs(budget):
        return ReportInputs(
            tenant_id=UUID(str(done["tenant"])),
            analysis_id=UUID(done["aid"]),
            snapshot=ctx.snapshot,
            snapshot_hash=done["hash"],
            incident=ctx.incident,
            engine_version=ctx.engine_version,
            evaluation_budget=budget,
            checkpoint=lambda: None,
            progress=lambda fraction, message="": None,
            plan=plan,
        )

    assert jobs.envelope(inputs(needed)).plan_id == done["rec"]
    with pytest.raises(PermanentError) as failed:
        jobs.envelope(inputs(needed - 1))
    assert failed.value.code == "EVALUATION_BUDGET_EXHAUSTED"
