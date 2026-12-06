"""The real resilience computations (app.resilience.jobs) through the real app, PostgreSQL (RLS,
app role) and the worker loop, read back through the RES-02 / RES-04 GET routes.

Not a golden test: the hand-checked numbers live in test_n1.py / test_robust.py. Here the stored
report must equal what the pure function returns for the same snapshot and budget, i.e. the
platform stores and serves exactly the engine's report. Skipped unless TRACE_TEST_PG_ADMIN_URL
is set (uv sync --group platform).
"""

from __future__ import annotations

import os

import pytest

if not os.environ.get("TRACE_TEST_PG_ADMIN_URL"):
    pytest.skip("needs TRACE_TEST_PG_ADMIN_URL (PostgreSQL)", allow_module_level=True)
pytest.importorskip("sqlalchemy", reason="needs: uv sync --group platform")

from app.domain.v2.analysis import RobustnessReport, VulnerabilityReport
from app.engine.simulator import DeterministicEngine
from app.platform.snapshot_store import SnapshotStore
from app.resilience import jobs
from app.resilience.n1 import DEMO_TEMPLATE, scan
from tests.platform.test_analyses import activate, demo_doc, draft, report, url, work

BUDGET = 100  # trace_analysis_max_simulations default


@pytest.fixture()
def org(engines, tenants, member):
    a, _ = tenants
    doc = demo_doc()
    return {"tenant": a, "doc": doc, "hash": activate(engines, a, doc), "cookies": member(a)}


def _create(client, org, key, kind, incident=None):
    body = {"kind": kind, "snapshot_hash": org["hash"], "idempotency_key": key}
    if incident:
        body["incident_uuid"] = incident
    return client.post(url(org["tenant"], "analyses"), json=body, headers=org["cookies"])


def test_n1_scan_job_stores_and_serves_the_engine_report(client, org, engines):
    vulns = url(org["tenant"], "vulnerabilities")
    assert client.get(vulns, headers=org["cookies"]).status_code == 404

    created = _create(client, org, "res-n1-0001", "n1_scan")
    assert created.status_code == 202, created.text
    assert work(engines) == [True]
    job = client.get(
        url(org["tenant"], "analyses", created.json()["analysis_id"]), headers=org["cookies"]
    ).json()["job"]
    assert job["status"] == "succeeded", job
    assert job["result"]["origin"] == "ENGINE"

    got = client.get(vulns, headers=org["cookies"])
    assert got.status_code == 200, got.text
    served = VulnerabilityReport.model_validate(got.json())
    assert served.model_dump(mode="json") == job["result"]["report"]

    snapshot = SnapshotStore(engines[0]).load_by_hash(org["tenant"], org["hash"])
    direct = scan(
        snapshot,
        DeterministicEngine(),
        engine_version=served.provenance.engine_version,
        template=DEMO_TEMPLATE,
        evaluation_budget=BUDGET,
    )
    assert served == direct
    assert served.provenance.origin == "ENGINE"
    assert served.coverage.evaluations_used <= BUDGET
    assert {v.failure.value for v in served.failures} == {"VEHICLE", "DRIVER"}


def test_robustness_job_and_route(client, org, engines, tenants, member):
    inc = report(client, org["tenant"], org["cookies"], draft(org["doc"]), key="res-inc-0001")
    assert inc.status_code == 201, inc.text
    created = _create(client, org, "res-rob-0001", "robustness", inc.json()["incident_uuid"])
    assert created.status_code == 202, created.text
    aid = created.json()["analysis_id"]
    route = url(org["tenant"], "analyses", aid, "robustness")
    assert client.get(route, headers=org["cookies"]).status_code == 404  # not run yet

    assert work(engines) == [True]
    got = client.get(route, headers=org["cookies"])
    assert got.status_code == 200, got.text
    served = RobustnessReport.model_validate(got.json())
    assert served.provenance.origin == "ENGINE"
    assert served.parameter == "repair_min"
    assert served.grid_values == jobs.DURATION_GRID
    assert 1 <= len(served.rows) <= jobs.TOP_K
    assert all(len(r.costs) == len(jobs.DURATION_GRID) for r in served.rows)

    _, b = tenants
    other = member(b)
    assert client.get(route, headers=other).status_code == 404
    assert client.get(url(b, "analyses", aid, "robustness"), headers=other).status_code == 404
    assert client.get(url(org["tenant"], "vulnerabilities"), headers=other).status_code == 404
