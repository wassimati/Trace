"""Report analyses (n1_scan, robustness) through the real app, PostgreSQL (RLS, app role) and
the real worker loop: the platform half of RES-02 / RES-04 (app/jobs/analysis_reports.py).

The resilience algorithms are Aya 2's and are NOT exercised here. The computations registered
below are TEST FIXTURES: `no_action_scan` evaluates "vehicle X is out for the whole horizon,
no recovery" once per vehicle with the real snapshot engine, so its numbers are genuine engine
output (origin ENGINE) but it is not an N-1 scan (no recovery search). It only proves the
platform stores what a computation returns, for the right snapshot, tenant and job.
"""

from __future__ import annotations

import threading
import time
import uuid

import pytest
from sqlalchemy import text

from app.domain.incident import VehicleBreakdownIncident
from app.domain.v2.analysis import (
    FailureKind,
    Provenance,
    RobustnessReport,
    RobustnessRow,
    SearchCoverage,
    Vulnerability,
    VulnerabilityReport,
)
from app.domain.v2.jobs import JobKind, JobStatus
from app.engine.snapshot_engine import SnapshotEngine
from app.jobs import analysis_reports
from app.jobs.analysis_reports import ReportInputs, register_report, unregister_report
from app.jobs.handlers import REGISTRY
from app.jobs.store import JobStore
from app.platform.analysis_store import AnalysisStore, NewAnalysis
from app.platform.snapshot_store import SnapshotStore
from tests.platform.test_analyses import activate, demo_doc, draft, report, url, work

FIXTURE_VEHICLES = 4
"""Vehicles evaluated by the test fixture (keeps the test fast)."""


# ------------------------------------------------------------------ test-only computations


def no_action_scan(inputs: ReportInputs) -> VulnerabilityReport:
    """TEST FIXTURE (see module docstring): one real engine evaluation per vehicle."""
    engine = SnapshotEngine()
    prepared = engine.prepare(inputs.snapshot)
    rows, provenance = [], None
    vehicles = sorted(v.id for v in inputs.snapshot.vehicles)[:FIXTURE_VEHICLES]
    for n, vehicle in enumerate(vehicles):
        inputs.checkpoint()
        ev = engine.impact(
            prepared,
            VehicleBreakdownIncident(
                id=f"N1-{vehicle}",
                target_vehicle_id=vehicle,
                at=0,
                decision_time=0,
                repair_min=None,
            ),
        )
        provenance = ev.provenance
        rows.append(
            Vulnerability(
                failure=FailureKind.VEHICLE,
                subject_id=vehicle,
                cost_without_recovery=ev.metrics.objective,
                cost_after_recovery=ev.metrics.objective,
                critical_breaches_after_recovery=ev.metrics.critical_breaches,
            )
        )
        inputs.progress((n + 1) / (len(vehicles) + 1), f"vehicle {vehicle}")
    rows.sort(key=lambda v: (-v.cost_after_recovery.amount_minor, v.subject_id))
    assert provenance is not None
    return VulnerabilityReport(
        provenance=provenance,
        failures=tuple(rows),
        coverage=SearchCoverage(
            strategy="test-fixture-no-action",
            evaluation_budget=inputs.evaluation_budget,
            evaluations_used=len(rows),
        ),
    )


def other_snapshot_scan(inputs: ReportInputs) -> VulnerabilityReport:
    """Returns a genuine report whose provenance names another snapshot."""
    real = no_action_scan(inputs)
    wrong = Provenance(
        origin=real.provenance.origin,
        snapshot_hash="sha256:" + "0" * 64,
        engine_version=real.provenance.engine_version,
    )
    return real.model_copy(update={"provenance": wrong})


@pytest.fixture()
def registered():
    """Registers test computations in place of the real ones; always restores what was
    registered before (n1_scan is wired to Aya 2's scan, robustness to nothing)."""
    before = {k: analysis_reports.compute_for(k) for k in ("n1_scan", "robustness")}
    kinds: list[str] = []

    def add(kind: str, compute) -> None:
        unregister_report(kind)
        register_report(kind, compute)
        kinds.append(kind)

    yield add
    for kind in kinds:
        unregister_report(kind)
        if before[kind] is not None:
            register_report(kind, before[kind])
    assert {k: analysis_reports.compute_for(k) for k in before} == before
    assert JobKind.ANALYSIS_ROBUSTNESS not in REGISTRY


@pytest.fixture()
def org(engines, tenants, client, member):
    a, _ = tenants
    doc = demo_doc()
    return {"tenant": a, "doc": doc, "hash": activate(engines, a, doc), "cookies": member(a)}


def create(client, org, key: str, kind: str = "n1_scan", incident: str | None = None):
    body = {"kind": kind, "snapshot_hash": org["hash"], "idempotency_key": key}
    if incident is not None:
        body["incident_uuid"] = incident
    return client.post(url(org["tenant"], "analyses"), json=body, headers=org["cookies"])


def fetch(client, org, analysis_id: str) -> dict:
    return client.get(url(org["tenant"], "analyses", analysis_id), headers=org["cookies"]).json()


# ------------------------------------------------------------------ tests


def test_unregistered_report_kinds_answer_501_and_create_nothing(client, org, engines):
    a = org["tenant"]
    for kind, ticket in (("robustness", "RES-04"),):
        r = create(client, org, f"rep-501-{kind}", kind=kind)
        assert r.status_code == 501, r.text
        err = r.json()["error"]
        assert err["code"] == "NOT_IMPLEMENTED"
        assert err["details"] == {"ticket": ticket, "owner": "Aya 2"}
    direct = client.post(
        url(a, "jobs"),
        json={"kind": "analysis.robustness", "idempotency_key": "rep-501-jobs", "payload": {}},
        headers=org["cookies"],
    )
    assert direct.status_code == 501
    with engines[1].connect() as c:
        assert c.execute(text("SELECT count(*) FROM analyses")).scalar_one() == 0


def test_n1_scan_runs_on_the_worker_and_stores_the_engine_report(client, org, engines, registered):
    registered("n1_scan", no_action_scan)
    created = create(client, org, "rep-n1-0001")
    assert created.status_code == 202, created.text
    view = created.json()
    assert view["kind"] == "n1_scan" and view["job"]["kind"] == "analysis.n1_scan"
    assert view["job"]["status"] == "queued" and view["scenarios"] == []

    replay = create(client, org, "rep-n1-0001")
    assert replay.status_code == 200 and replay.json()["analysis_id"] == view["analysis_id"]
    conflict = create(client, org, "rep-n1-0001", kind="recover", incident=str(uuid.uuid4()))
    assert conflict.status_code == 409
    assert conflict.json()["error"]["code"] == "IDEMPOTENCY_CONFLICT"

    assert work(engines) == [True]
    done = fetch(client, org, view["analysis_id"])
    job = done["job"]
    assert job["status"] == "succeeded", job
    result = job["result"]
    assert result["schema"] == "analysis.n1_scan/1" and result["origin"] == "ENGINE"
    assert result["provenance"]["snapshot_hash"] == org["hash"]
    assert result["provenance"]["evaluation_budget"] == 100
    assert result["provenance"]["incident_uuid"] is None
    stored = VulnerabilityReport.model_validate(result["report"])
    assert stored.provenance.snapshot_hash == org["hash"]
    assert len(stored.failures) == FIXTURE_VEHICLES and stored.coverage.exhaustive is False
    assert done["scenarios"] == [] and done["recommended_plan_id"] is None

    # same report through the read methods Aya 2's GET handlers use
    store = AnalysisStore(engines[0])
    aid = uuid.UUID(view["analysis_id"])
    assert store.report(org["tenant"], aid, "n1_scan") == result["report"]
    assert store.report(org["tenant"], aid, "robustness") is None
    latest = store.latest_report(org["tenant"], "n1_scan", org["hash"])
    assert latest is not None and latest.analysis_id == aid
    with engines[1].connect() as c:
        row = c.execute(
            text("SELECT result_schema, engine_version, completed_at FROM analyses")
        ).one()
    assert row.result_schema == "analysis.n1_scan/1" and row.engine_version
    assert row.completed_at is not None

    events = client.get(url(org["tenant"], "jobs", job["job_id"], "events"), headers=org["cookies"])
    kinds = [e["type"] for e in events.json()]
    assert kinds[0] == "QUEUED" and kinds[-1] == "SUCCEEDED" and "PROGRESS" in kinds


def test_kind_rules_for_incident_uuid(client, org, registered):
    registered("n1_scan", no_action_scan)
    registered("robustness", lambda inputs: pytest.fail("not reached"))
    with_incident = create(client, org, "rep-rule-001", incident=str(uuid.uuid4()))
    assert with_incident.status_code == 422
    assert with_incident.json()["error"]["details"]["errors"][0]["loc"] == ["incident_uuid"]
    without = create(client, org, "rep-rule-002", kind="robustness")
    assert without.status_code == 422
    unknown = create(client, org, "rep-rule-003", kind="robustness", incident=str(uuid.uuid4()))
    assert unknown.status_code == 422 and unknown.json()["error"]["code"] == "UNKNOWN_INCIDENT"


def test_robustness_receives_the_engine_incident(client, org, engines, registered):
    seen: dict = {}

    def fixture_grid(inputs: ReportInputs) -> RobustnessReport:
        """TEST FIXTURE: no-action objective of the stored incident, one grid value."""
        seen["incident"] = inputs.incident
        engine = SnapshotEngine()
        ev = engine.impact(engine.prepare(inputs.snapshot), inputs.incident)
        return RobustnessReport(
            provenance=ev.provenance,
            parameter="repair_min",
            grid_values=(inputs.incident.repair_min,),
            rows=(
                RobustnessRow(
                    plan_id=ev.plan_id,
                    costs=(ev.metrics.objective,),
                    max_regret=ev.metrics.objective.model_copy(update={"amount_minor": 0}),
                ),
            ),
        )

    registered("robustness", fixture_grid)
    inc = report(client, org["tenant"], org["cookies"], draft(org["doc"]), key="rep-inc-0001")
    assert inc.status_code == 201, inc.text
    incident_uuid = inc.json()["incident_uuid"]
    created = create(client, org, "rep-rob-0001", kind="robustness", incident=incident_uuid)
    assert created.status_code == 202, created.text
    assert work(engines) == [True]
    job = fetch(client, org, created.json()["analysis_id"])["job"]
    assert job["status"] == "succeeded", job
    assert job["result"]["schema"] == "analysis.robustness/1"
    assert job["result"]["provenance"]["incident_uuid"] == incident_uuid
    assert isinstance(seen["incident"], VehicleBreakdownIncident)
    assert seen["incident"].target_vehicle_id == "T-07" and seen["incident"].repair_min == 90


def test_report_for_another_snapshot_or_kind_is_never_stored(client, org, engines, registered):
    registered("n1_scan", other_snapshot_scan)
    registered("robustness", no_action_scan)  # wrong report type for the kind
    view = create(client, org, "rep-bad-0001").json()
    assert work(engines) == [True]
    job = fetch(client, org, view["analysis_id"])["job"]
    assert job["status"] == "failed" and job["error_code"] == "REPORT_SNAPSHOT_MISMATCH"
    assert job["attempt"] == 1 and job["result"] is None  # permanent: no retry

    inc = report(client, org["tenant"], org["cookies"], draft(org["doc"]), key="rep-inc-0002")
    rob = create(client, org, "rep-bad-0002", "robustness", inc.json()["incident_uuid"]).json()
    assert work(engines) == [True]
    job = fetch(client, org, rob["analysis_id"])["job"]
    assert job["status"] == "failed" and job["error_code"] == "REPORT_TYPE_MISMATCH"

    store = AnalysisStore(engines[0])
    assert store.latest_report(org["tenant"], "n1_scan", org["hash"]) is None
    with engines[1].connect() as c:
        assert (
            c.execute(
                text("SELECT count(*) FROM analyses WHERE completed_at IS NOT NULL")
            ).scalar_one()
            == 0
        )


def test_other_tenant_sees_nothing(client, org, engines, tenants, member, registered):
    registered("n1_scan", no_action_scan)
    _, b = tenants
    view = create(client, org, "rep-iso-0001").json()
    assert work(engines) == [True]
    other = client.get(url(b, "analyses", view["analysis_id"]), headers=member(b))
    assert other.status_code == 404
    store = AnalysisStore(engines[0])
    aid = uuid.UUID(view["analysis_id"])
    assert store.report(b, aid, "n1_scan") is None
    assert store.latest_report(b, "n1_scan", org["hash"]) is None
    assert store.report(org["tenant"], aid, "n1_scan") is not None


def test_latest_report_is_the_newest_succeeded_one(client, org, engines, registered):
    registered("n1_scan", no_action_scan)
    first = create(client, org, "rep-new-0001").json()
    assert work(engines) == [True]
    second = create(client, org, "rep-new-0002").json()
    assert work(engines) == [True]
    store = AnalysisStore(engines[0])
    latest = store.latest_report(org["tenant"], "n1_scan", org["hash"])
    assert latest.analysis_id == uuid.UUID(second["analysis_id"]) != uuid.UUID(first["analysis_id"])

    # a newer analysis that is only queued, then one that fails, never replaces it
    create(client, org, "rep-new-0003")
    assert (
        store.latest_report(org["tenant"], "n1_scan", org["hash"]).analysis_id == latest.analysis_id
    )
    unregister_report("n1_scan")
    registered("n1_scan", other_snapshot_scan)
    assert work(engines) == [True]
    assert (
        store.latest_report(org["tenant"], "n1_scan", org["hash"]).analysis_id == latest.analysis_id
    )
    assert store.latest_report(org["tenant"], "n1_scan", "sha256:" + "1" * 64) is None


def test_cancel_stops_a_running_report(org, engines, registered):
    started = threading.Event()

    def slow(inputs: ReportInputs) -> VulnerabilityReport:
        """Spins on checkpoints until the job is cancelled (bounded)."""
        inputs.progress(0.1, "waiting")
        started.set()
        deadline = time.monotonic() + 20
        while time.monotonic() < deadline:
            inputs.checkpoint()
            time.sleep(0.02)
        return no_action_scan(inputs)

    registered("n1_scan", slow)
    rec, _ = AnalysisStore(engines[0]).create(
        org["tenant"],
        NewAnalysis("n1_scan", None, org["hash"], "rep-cancel-01"),
        max_simulations=100,
    )
    worker = threading.Thread(target=work, args=(engines,))
    worker.start()
    assert started.wait(30)
    store = JobStore(engines[0])
    store.request_cancel(org["tenant"], rec.job.job_id)
    worker.join(timeout=60)
    job = store.get(org["tenant"], rec.job.job_id)
    assert job.status == JobStatus.CANCELLED and job.result is None
    assert AnalysisStore(engines[0]).latest_report(org["tenant"], "n1_scan", org["hash"]) is None


# ------------------------------------------------------------------ the real RES-02 scan


def test_real_n1_scan_runs_on_the_worker_and_matches_aya2s_scan(client, org, engines):
    """n1_scan is wired to Aya 2's scan (app.jobs.resilience_reports). Through the job the
    stored report must be exactly what her scan returns for the same snapshot and budget
    (equivalence of the wiring, not a golden value), from the engine, within the budget."""
    from app.engine.simulator import ENGINE_VERSION, DeterministicEngine
    from app.jobs.resilience_reports import UNTIL_END_OF_DAY
    from app.resilience.n1 import scan

    r = create(client, org, "rep-real-n1")
    assert r.status_code == 202, r.text
    assert work(engines) == [True]
    view = fetch(client, org, r.json()["analysis_id"])
    assert view["job"]["status"] == "succeeded", view
    result = client.get(
        url(org["tenant"], "jobs", view["job"]["job_id"]), headers=org["cookies"]
    ).json()["result"]
    assert result["schema"] == "analysis.n1_scan/1" and result["origin"] == "ENGINE"

    snapshot = SnapshotStore(engines[0]).load_by_hash(org["tenant"], org["hash"])
    assert snapshot is not None
    budget = result["report"]["coverage"]["evaluation_budget"]
    direct = scan(
        snapshot,
        DeterministicEngine(),
        engine_version=ENGINE_VERSION,
        template=UNTIL_END_OF_DAY,
        evaluation_budget=budget,
    )
    assert result["report"] == direct.model_dump(mode="json")
    assert result["report"]["provenance"]["snapshot_hash"] == org["hash"]
    assert result["report"]["coverage"]["evaluations_used"] <= budget
    assert result["report"]["failures"], "the demo has vehicles that carry cargo"


def test_real_n1_scan_stops_when_cancelled_between_evaluations(org, engines):
    """The adapter checkpoints before every engine call: a checkpoint that raises stops the
    scan at its first evaluation (no partial report)."""
    from app.domain.v2.snapshot import WorldSnapshotV2
    from app.jobs.analysis_reports import ReportInputs
    from app.jobs.resilience_reports import n1_scan

    class Stop(Exception):
        pass

    calls = []

    def checkpoint():
        calls.append(1)
        raise Stop

    snapshot = WorldSnapshotV2.model_validate({**org["doc"], "tenant_id": str(org["tenant"])})
    inputs = ReportInputs(
        tenant_id=org["tenant"],
        analysis_id=uuid.uuid4(),
        snapshot=snapshot,
        snapshot_hash=org["hash"],
        incident=None,
        engine_version="x",
        evaluation_budget=100,
        checkpoint=checkpoint,
        progress=lambda f, m: None,
    )
    with pytest.raises(Stop):
        n1_scan(inputs)
    assert calls == [1]


def test_get_vulnerabilities_serves_the_latest_scan_of_the_active_snapshot_only(
    client, org, engines
):
    from tests.platform.test_analyses import activate_settings_only

    vuln = url(org["tenant"], "vulnerabilities")
    r = client.get(vuln, headers=org["cookies"])
    assert r.status_code == 404, r.text  # no scan yet

    created = create(client, org, "rep-vuln-1")
    assert created.status_code == 202, created.text
    assert work(engines) == [True]
    view = fetch(client, org, created.json()["analysis_id"])
    assert view["job"]["status"] == "succeeded", view
    stored = AnalysisStore(engines[0]).report(
        org["tenant"], uuid.UUID(view["analysis_id"]), "n1_scan"
    )
    r = client.get(vuln, headers=org["cookies"])
    assert r.status_code == 200, r.text
    assert r.json() == stored
    assert r.json()["provenance"]["snapshot_hash"] == org["hash"]

    # another snapshot becomes active: the old scan is not served for it
    activate_settings_only(engines, org["tenant"], {**org["doc"], "horizon_min": 4320})
    r = client.get(vuln, headers=org["cookies"])
    assert r.status_code == 404, r.text
