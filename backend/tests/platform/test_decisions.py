"""ENG-06: decision approval through the real app, PostgreSQL (RLS, app role, advisory locks)
and the real worker. Snapshots are compiled from network records and activated exactly as in
production. Every refusal is checked to write nothing (no decision, audit or outbox row).
"""

from __future__ import annotations

import json
import threading
import time
import uuid
from concurrent.futures import ThreadPoolExecutor

import pytest
from sqlalchemy import text
from sqlalchemy.exc import ProgrammingError

from app.engine.simulator import ENGINE_VERSION
from app.platform.audit import verify_chain
from app.platform.db import lock_operational_state, tenant_tx
from app.platform.decision_store import DecisionStore
from app.platform.network_store import NetworkStore
from app.platform.snapshot_store import CompileSettings, SnapshotStore
from tests.platform.conftest import ALL
from tests.platform.test_analyses import (
    ENTITIES,
    SETTINGS_KEYS,
    activate,
    analyse,
    demo_doc,
    draft,
    minor,
    report,
    url,
    work,
)

LIMIT = 1_000_000  # 10 000.00 EUR, above every demo objective


# ------------------------------------------------------------------ helpers


def counts(engines, tenant) -> dict[str, int]:
    _, migrator = engines
    with migrator.begin() as c:
        return {
            "decisions": c.execute(
                text("SELECT count(*) FROM decisions WHERE tenant_id = :t"), {"t": tenant}
            ).scalar_one(),
            "audit": c.execute(
                text("SELECT count(*) FROM audit_log WHERE tenant_id = :t"), {"t": tenant}
            ).scalar_one(),
            "outbox": c.execute(
                text(
                    "SELECT count(*) FROM outbox WHERE tenant_id = :t"
                    " AND topic = 'decision.approved'"
                ),
                {"t": tenant},
            ).scalar_one(),
        }


NOTHING = {"decisions": 0, "audit": 0, "outbox": 0}


def analysed(client, engines, tenant, cookies, doc, snapshot_hash, key, **draft_kw):
    """Report the incident, run the recover analysis to completion; returns the view."""
    r = report(client, tenant, cookies, draft(doc, **draft_kw), key=f"inc-{key}")
    assert r.status_code == 201, r.text
    created = analyse(client, tenant, cookies, r.json()["incident_uuid"], snapshot_hash, key)
    assert created.status_code == 202, created.text
    assert work(engines) == [True]
    view = client.get(url(tenant, "analyses", created.json()["analysis_id"]), headers=cookies)
    assert view.json()["job"]["status"] == "succeeded", view.text
    return view.json()


def best(view) -> dict:
    return next(s for s in view["scenarios"] if s["plan_id"] == view["recommended_plan_id"])


def body(view, scenario, key: str, **over) -> dict:
    return {
        "analysis_id": view["analysis_id"],
        "plan_id": scenario["plan_id"],
        "base_snapshot_hash": view["snapshot_hash"],
        "expected_objective": scenario["metrics"]["objective"],
        "comment": "approved in test",
        "idempotency_key": key,
        **over,
    }


def approve(client, tenant, cookies, payload):
    return client.post(url(tenant, "decisions"), json=payload, headers=cookies)


def code(r) -> str:
    return r.json()["error"]["code"]


@pytest.fixture()
def ready(engines, tenants, client, member):
    """Tenant A: demo snapshot active, an approver (limit 10 000 EUR, all sites) and a
    succeeded recover analysis for the T-07 breakdown."""
    a, _ = tenants
    doc = demo_doc()
    digest = activate(engines, a, doc)
    cookies = member(a, approval_limit_minor=LIMIT)
    view = analysed(client, engines, a, cookies, doc, digest, "an-dec-0001")
    return {"tenant": a, "doc": doc, "hash": digest, "cookies": cookies, "view": view}


# ------------------------------------------------------------------ happy path


def test_approve_end_to_end_record_audit_outbox_log_and_replay(client, ready, engines):
    a, cookies, view = ready["tenant"], ready["cookies"], ready["view"]
    plan = best(view)
    # the recommended plan is the golden best compound plan (hand-computed oracle, QA-01)
    best_golden = min(g["metrics"]["objective_eur"] for g in golden_all() if g.get("feasible"))
    assert plan["metrics"]["objective"]["amount_minor"] == minor(best_golden)

    r = approve(client, a, cookies, body(view, plan, "dec-e2e-0001"))
    assert r.status_code == 201, r.text
    rec = r.json()
    assert rec["status"] == "APPROVED" and rec["sequence"] == 1
    assert rec["plan_id"] == plan["plan_id"] and rec["analysis_id"] == view["analysis_id"]
    assert rec["snapshot_hash"] == ready["hash"] and rec["engine_version"] == ENGINE_VERSION
    assert rec["objective"] == plan["metrics"]["objective"]
    assert rec["previous_record_hash"] is None and rec["record_hash"].startswith("sha256:")
    assert counts(engines, a) == {"decisions": 1, "audit": 1, "outbox": 1}

    _, migrator = engines
    with migrator.begin() as c:
        row = c.execute(text("SELECT plan, evidence, request FROM decisions")).one()
        audit = c.execute(text("SELECT actor, action, subject, data FROM audit_log")).one()
        event = c.execute(
            text("SELECT payload, published_at FROM outbox WHERE topic = 'decision.approved'")
        ).one()
        stored = c.execute(
            text("SELECT detail->'plan' FROM analysis_scenarios WHERE plan_id = :p"),
            {"p": plan["plan_id"]},
        ).scalar_one()
    assert row.plan == stored  # the approved actions are the stored ones, copied
    assert (
        row.evidence["matches_stored_result"] and row.evidence["provenance"]["origin"] == "ENGINE"
    )
    assert row.evidence["unverified_hard_constraints"] == []
    assert [x["code"] for x in row.evidence["informational_limitations"]] == ["VEHICLE_COST_PER_KM"]
    assert row.evidence["touched_sites"]
    assert audit.action == "decision.approved" and audit.subject == f"decision:{rec['decision_id']}"
    assert audit.data["record_hash"] == rec["record_hash"]
    assert event.published_at is None  # written, not delivered (PLT-04 relay does not exist)
    assert event.payload["decision_id"] == rec["decision_id"]
    assert {"event_id", "tenant_id", "correlation_id", "occurred_at"} <= event.payload.keys()

    # replay: same key, same body -> the first record, 200, nothing new
    again = approve(client, a, cookies, body(view, plan, "dec-e2e-0001"))
    assert again.status_code == 200 and again.json() == rec
    # same key, different body -> 409
    other = approve(client, a, cookies, body(view, plan, "dec-e2e-0001", comment="changed"))
    assert other.status_code == 409 and code(other) == "IDEMPOTENCY_CONFLICT"
    assert counts(engines, a) == {"decisions": 1, "audit": 1, "outbox": 1}

    log = client.get(url(a, "decisions"), headers=cookies)
    assert log.status_code == 200 and log.json()["items"] == [rec]
    assert DecisionStore(engines[0]).verify_chain(a) is None
    with tenant_tx(engines[0], a) as conn:
        assert verify_chain(conn, a) is None

    metrics = client.get("/metrics").text
    assert 'trace_decision_approvals_total{outcome="approved"} 1' in metrics
    assert 'trace_decision_approvals_total{outcome="replayed"} 1' in metrics
    assert 'trace_decision_approvals_total{outcome="conflict"} 1' in metrics
    assert str(a) not in metrics and rec["decision_id"] not in metrics


def golden_all() -> list[dict]:
    from tests.platform.test_analyses import GOLDEN

    return GOLDEN["scenarios"]


def test_one_approved_decision_per_snapshot(client, ready, engines):
    a, cookies, view = ready["tenant"], ready["cookies"], ready["view"]
    plans = [s for s in view["scenarios"] if s["feasible"]]
    assert len(plans) >= 2
    first = approve(client, a, cookies, body(view, plans[0], "dec-one-0001"))
    assert first.status_code == 201
    second = approve(client, a, cookies, body(view, plans[1], "dec-one-0002"))
    assert second.status_code == 409 and code(second) == "DECISION_EXISTS"
    assert second.json()["error"]["details"]["decision_id"] == first.json()["decision_id"]
    assert counts(engines, a)["decisions"] == 1


# ------------------------------------------------------------------ stale state (mandatory demo)


def test_stale_plan_demo_edit_rejects_then_new_snapshot_and_analysis_approve(
    client, ready, engines
):
    a, cookies, view, doc = ready["tenant"], ready["cookies"], ready["view"], ready["doc"]
    plan = best(view)
    _, migrator = engines
    with migrator.begin() as c:
        actions = c.execute(
            text("SELECT detail->'plan'->'actions' FROM analysis_scenarios WHERE plan_id = :p"),
            {"p": plan["plan_id"]},
        ).scalar_one()
    vehicle = next(x["vehicle_id"] for x in actions if x["type"] == "REASSIGN_LEGS")

    # 1. the operator's world changes: the replacement vehicle is no longer available
    network = NetworkStore(engines[0])
    current = network.get(a, "vehicles", vehicle)
    data = {**current.data, "available_until": 400}
    network.replace(a, "vehicles", vehicle, data, expected_version=current.version)

    # 2. the old plan is refused: records no longer compile to the active snapshot
    r = approve(client, a, cookies, body(view, plan, "dec-stale-0001"))
    assert r.status_code == 409 and code(r) == "STALE_SNAPSHOT", r.text
    assert r.json()["error"]["details"]["changed"] == [
        {"entity": "vehicles", "id": vehicle, "change": "modified"}
    ]
    assert counts(engines, a) == NOTHING

    # 3. compile + activate the new state: the old plan is still refused (snapshot changed)
    snaps = SnapshotStore(engines[0])
    settings = CompileSettings.model_validate(
        {**{k: doc[k] for k in SETTINGS_KEYS}, "costs": doc["costs"], "revision": 2}
    )
    compiled = snaps.compile(a, settings)
    snaps.activate(a, compiled.snapshot.snapshot_uuid)
    new_hash = compiled.snapshot.content_hash
    assert new_hash != ready["hash"]
    r = approve(client, a, cookies, body(view, plan, "dec-stale-0002"))
    assert r.status_code == 409 and code(r) == "STALE_SNAPSHOT"
    assert r.json()["error"]["details"]["active_snapshot_hash"] == new_hash
    # claiming the new snapshot for the old analysis does not help either
    r = approve(client, a, cookies, body(view, plan, "dec-stale-0003", base_snapshot_hash=new_hash))
    assert r.status_code == 409 and code(r) == "STALE_SNAPSHOT"
    assert counts(engines, a) == NOTHING

    # 4. a new analysis on the new snapshot no longer uses the vehicle; approving it works
    fresh = analysed(client, engines, a, cookies, doc, new_hash, "an-dec-0002")
    new_plan = best(fresh)
    r = approve(client, a, cookies, body(fresh, new_plan, "dec-stale-0004"))
    assert r.status_code == 201, r.text
    assert r.json()["snapshot_hash"] == new_hash
    with migrator.begin() as c:
        used = c.execute(
            text("SELECT plan FROM decisions WHERE id = :i"), {"i": r.json()["decision_id"]}
        ).scalar_one()
    assert vehicle not in str(used)


def test_an_edited_then_restored_record_still_counts_as_a_change(client, ready, engines):
    a, cookies, view = ready["tenant"], ready["cookies"], ready["view"]
    network = NetworkStore(engines[0])
    current = network.get(a, "sites", "HUB-N")
    edited = network.replace(
        a, "sites", "HUB-N", {**current.data, "name": "renamed"}, expected_version=current.version
    )
    network.replace(a, "sites", "HUB-N", current.data, expected_version=edited.version)
    r = approve(client, a, cookies, body(view, best(view), "dec-wm-0001"))
    assert r.status_code == 409 and code(r) == "STALE_SNAPSHOT"
    assert r.json()["error"]["details"]["changed"][0]["id"] == "watermark"


def test_an_edit_in_flight_blocks_the_approval_until_it_commits(client, ready, engines):
    """No time-of-check/time-of-use gap: an uncommitted network write holds the shared
    operational-state lock; the approval waits for it, then sees the change."""
    a, cookies, view = ready["tenant"], ready["cookies"], ready["view"]
    result: dict = {}

    def run():
        result["r"] = approve(client, a, cookies, body(view, best(view), "dec-race-0001"))

    with tenant_tx(engines[0], a) as conn:
        lock_operational_state(conn, a, exclusive=False)
        conn.execute(
            text(
                "UPDATE network_records SET data = jsonb_set(data, '{capacity,pallets}', '1'),"
                " version = version + 1, updated_at = now()"
                " WHERE entity = 'vehicles' AND record_id = 'T-07'"
            )
        )
        worker = threading.Thread(target=run)
        worker.start()
        time.sleep(1.0)
        assert worker.is_alive()  # blocked on the lock, not committed in between
    worker.join(timeout=30)
    r = result["r"]
    assert r.status_code == 409 and code(r) == "STALE_SNAPSHOT"
    assert counts(engines, a) == NOTHING


def test_an_approval_in_flight_blocks_network_writes_until_it_commits(ready, engines, pg_urls):
    """The approver's exclusive lock is held on its own connection (separate pool), so the
    edit can only be waiting for the lock, not for a pooled connection."""
    from app.platform.db import make_engine

    a = ready["tenant"]
    network = NetworkStore(engines[0])
    current = network.get(a, "sites", "HUB-N")
    done = threading.Event()
    errors: list[BaseException] = []

    def edit():
        try:
            network.replace(
                a, "sites", "HUB-N", {**current.data, "name": "x"}, expected_version=current.version
            )
            done.set()
        except BaseException as exc:  # surfaced below
            errors.append(exc)

    approver = make_engine(pg_urls["app"], pool_size=1)
    try:
        with tenant_tx(approver, a) as conn:
            lock_operational_state(conn, a, exclusive=True)
            t = threading.Thread(target=edit)
            t.start()
            time.sleep(1.0)
            assert not done.is_set() and not errors  # waiting for the approval
        t.join(timeout=30)
    finally:
        approver.dispose()
    assert done.is_set() and not errors


# ------------------------------------------------------------------ concurrency


def test_concurrent_identical_approvals_create_one_decision(client, ready, engines):
    a, cookies, view = ready["tenant"], ready["cookies"], ready["view"]
    payload = body(view, best(view), "dec-conc-0001")
    with ThreadPoolExecutor(8) as pool:
        results = list(pool.map(lambda _: approve(client, a, cookies, payload), range(8)))
    statuses = sorted(r.status_code for r in results)
    assert statuses == [200] * 7 + [201], [r.text for r in results]
    assert len({r.json()["decision_id"] for r in results}) == 1
    assert counts(engines, a) == {"decisions": 1, "audit": 1, "outbox": 1}


def test_concurrent_different_plans_exactly_one_wins(client, ready, engines):
    a, cookies, view = ready["tenant"], ready["cookies"], ready["view"]
    plans = [s for s in view["scenarios"] if s["feasible"]]
    payloads = [body(view, plans[i % len(plans)], f"dec-race-{i:04d}") for i in range(8)]
    with ThreadPoolExecutor(8) as pool:
        results = list(pool.map(lambda p: approve(client, a, cookies, p), payloads))
    won = [r for r in results if r.status_code == 201]
    assert len(won) == 1, [r.text for r in results]
    assert all(code(r) == "DECISION_EXISTS" for r in results if r.status_code != 201)
    assert counts(engines, a) == {"decisions": 1, "audit": 1, "outbox": 1}
    assert DecisionStore(engines[0]).verify_chain(a) is None


def test_same_idempotency_key_in_two_tenants_is_two_decisions(
    client, ready, engines, tenants, member
):
    a, b = tenants
    doc = demo_doc()
    hash_b = activate(engines, b, doc)
    cookies_b = member(b, approval_limit_minor=LIMIT)
    view_b = analysed(client, engines, b, cookies_b, doc, hash_b, "an-dec-0001")
    ra = approve(
        client, a, ready["cookies"], body(ready["view"], best(ready["view"]), "dec-key-0001")
    )
    rb = approve(client, b, cookies_b, body(view_b, best(view_b), "dec-key-0001"))
    assert ra.status_code == rb.status_code == 201
    assert ra.json()["decision_id"] != rb.json()["decision_id"]
    assert ra.json()["tenant_id"] == str(a) and rb.json()["tenant_id"] == str(b)


# ------------------------------------------------------------------ authorization


def test_approval_limit_and_site_scope(client, ready, engines, member):
    a, view = ready["tenant"], ready["view"]
    plan = best(view)
    cost = plan["metrics"]["objective"]["amount_minor"]
    cases = [
        (member(a), "APPROVAL_LIMIT_EXCEEDED"),  # no limit configured = may not approve
        (member(a, approval_limit_minor=cost - 1), "APPROVAL_LIMIT_EXCEEDED"),
        (member(a, approval_limit_minor=LIMIT, currency="USD"), "APPROVAL_LIMIT_EXCEEDED"),
        (member(a, approval_limit_minor=LIMIT, site_ids=["HUB-N"]), "OUTSIDE_SITE_SCOPE"),
        (member(a, [p for p in ALL if p != "decision:approve"], approval_limit_minor=LIMIT), None),
    ]
    for i, (cookies, expected) in enumerate(cases):
        r = approve(client, a, cookies, body(view, plan, f"dec-auth-{i:04d}"))
        assert r.status_code == 403, r.text
        assert code(r) == (expected or "FORBIDDEN")
    assert counts(engines, a) == NOTHING
    # exactly at the limit, with every site in scope: allowed
    sites = [s["id"] for s in ready["doc"]["sites"]]
    ok = member(a, approval_limit_minor=cost, site_ids=sites)
    assert approve(client, a, ok, body(view, plan, "dec-auth-ok")).status_code == 201


def test_limit_lowered_during_evaluation_is_rechecked_at_commit(
    client, ready, engines, monkeypatch
):
    """The membership is re-read (FOR SHARE) inside the commit transaction."""
    a, cookies, view = ready["tenant"], ready["cookies"], ready["view"]
    import app.platform.decision_store as ds

    original = ds.DecisionStore._evaluate
    _, migrator = engines

    def evaluate_then_revoke(self, *args, **kw):
        out = original(self, *args, **kw)
        with migrator.begin() as c:
            c.execute(text("UPDATE memberships SET approval_limit_minor = 1"))
        return out

    monkeypatch.setattr(ds.DecisionStore, "_evaluate", evaluate_then_revoke)
    r = approve(client, a, cookies, body(view, best(view), "dec-revoke-0001"))
    assert r.status_code == 403 and code(r) == "APPROVAL_LIMIT_EXCEEDED"
    assert counts(engines, a) == NOTHING


def test_authentication_csrf_cross_tenant_and_read_permission(
    client, ready, engines, tenants, member
):
    a, b = tenants
    view, cookies = ready["view"], ready["cookies"]
    payload = body(view, best(view), "dec-sec-0001")
    no_auth = client.post(url(a, "decisions"), json=payload, headers={"X-TRACE-CSRF": "1"})
    assert no_auth.status_code == 401
    no_csrf = client.post(url(a, "decisions"), json=payload, headers={"Cookie": cookies["Cookie"]})
    assert no_csrf.status_code == 403 and code(no_csrf) == "CSRF_REJECTED"
    cross_site = approve(client, a, {**cookies, "Origin": "https://evil.example"}, payload)
    assert cross_site.status_code == 403 and code(cross_site) == "CSRF_REJECTED"
    # a member of B cannot see or approve A's analysis, through either org path
    other = member(b, approval_limit_minor=LIMIT)
    assert approve(client, b, other, payload).status_code == 404
    assert approve(client, a, other, payload).status_code == 404
    assert client.get(url(a, "decisions"), headers=other).status_code == 404
    reader = member(a, ["decision:read"])
    assert client.get(url(a, "decisions"), headers=reader).status_code == 200
    assert approve(client, a, reader, payload).status_code == 403
    assert counts(engines, a) == NOTHING
    # same-origin browser request is accepted
    same = approve(client, a, {**cookies, "Origin": "http://testserver"}, payload)
    assert same.status_code == 201


def test_production_has_no_test_identity(make_client, ready):
    client = make_client(trace_env="production", trace_dev_auth=False)
    payload = body(ready["view"], best(ready["view"]), "dec-prod-0001")
    r = client.post(url(ready["tenant"], "decisions"), json=payload, headers=ready["cookies"])
    # TEN-02 exists (OidcIdentity) but is not configured here: no identity, no approval
    assert r.status_code == 503 and r.json()["error"]["code"] == "DISABLED"


# ------------------------------------------------------------------ integrity of the plan


def test_client_cannot_forge_the_objective_or_name_a_foreign_plan(client, ready, engines):
    a, cookies, view = ready["tenant"], ready["cookies"], ready["view"]
    plan = best(view)
    cheaper = {**plan["metrics"]["objective"], "amount_minor": 1}
    r = approve(client, a, cookies, body(view, plan, "dec-f-0001", expected_objective=cheaper))
    assert r.status_code == 409 and code(r) == "OBJECTIVE_MISMATCH"
    assert r.json()["error"]["details"]["evaluated"] == plan["metrics"]["objective"]
    r = approve(client, a, cookies, body(view, plan, "dec-f-0002", plan_id="P-INVENTED-1"))
    assert r.status_code == 404
    r = approve(client, a, cookies, body(view, plan, "dec-f-0003", analysis_id=str(uuid.uuid4())))
    assert r.status_code == 404
    extra = {**body(view, plan, "dec-f-0004"), "actions": [{"type": "NO_ACTION"}]}
    assert approve(client, a, cookies, extra).status_code == 422  # unknown fields refused
    assert counts(engines, a) == NOTHING


def test_tampered_stored_results_are_detected(client, ready, engines):
    """Database-side tampering with the stored scenario or provenance is caught by the fresh
    re-evaluation; the approval is refused."""
    a, cookies, view = ready["tenant"], ready["cookies"], ready["view"]
    plan = best(view)
    _, migrator = engines
    with migrator.begin() as c:
        c.execute(
            text(
                "UPDATE analysis_scenarios SET metrics = jsonb_set(metrics,"
                " '{objective,amount_minor}', '1') WHERE plan_id = :p"
            ),
            {"p": plan["plan_id"]},
        )
    forged = {**plan["metrics"]["objective"], "amount_minor": 1}
    r = approve(client, a, cookies, body(view, plan, "dec-t-0001", expected_objective=forged))
    assert r.status_code == 409 and code(r) == "EVALUATION_CHANGED"
    with migrator.begin() as c:
        c.execute(text("UPDATE jobs SET result = result - 'provenance'"))
    r = approve(client, a, cookies, body(view, plan, "dec-t-0002"))
    assert r.status_code == 409 and code(r) == "MISSING_PROVENANCE"
    assert counts(engines, a) == NOTHING


def test_stored_infeasible_plan_is_refused(client, ready, engines):
    a, cookies, view = ready["tenant"], ready["cookies"], ready["view"]
    plan = best(view)
    _, migrator = engines
    with migrator.begin() as c:
        c.execute(
            text("UPDATE analysis_scenarios SET feasible = false WHERE plan_id = :p"),
            {"p": plan["plan_id"]},
        )
    r = approve(client, a, cookies, body(view, plan, "dec-inf-0001"))
    assert r.status_code == 422 and code(r) == "PLAN_INFEASIBLE"
    assert counts(engines, a) == NOTHING


def test_engine_version_change_requires_a_new_analysis(client, ready, engines, monkeypatch):
    import app.engine.snapshot_engine as se

    monkeypatch.setattr(se, "ENGINE_VERSION", "9.9.9")
    a, cookies, view = ready["tenant"], ready["cookies"], ready["view"]
    r = approve(client, a, cookies, body(view, best(view), "dec-ver-0001"))
    assert r.status_code == 409 and code(r) == "ENGINE_VERSION_CHANGED"
    assert counts(engines, a) == NOTHING


def test_analysis_not_succeeded_is_refused(client, engines, tenants, member):
    a, _ = tenants
    doc = demo_doc()
    digest = activate(engines, a, doc)
    cookies = member(a, approval_limit_minor=LIMIT)
    inc = report(client, a, cookies, draft(doc), key="inc-q-0001").json()["incident_uuid"]
    queued = analyse(client, a, cookies, inc, digest, "an-q-0001").json()
    payload = {
        "analysis_id": queued["analysis_id"],
        "plan_id": "P-GREEDY-1",
        "base_snapshot_hash": digest,
        "expected_objective": {"amount_minor": 1, "currency": "EUR"},
        "idempotency_key": "dec-q-0001",
    }
    r = approve(client, a, cookies, payload)
    assert r.status_code == 409 and code(r) == "ANALYSIS_NOT_COMPLETE"
    assert r.json()["error"]["details"]["job_status"] == "queued"


def test_unverified_hard_constraints_fail_closed(client, engines, tenants, member):
    """Site opening hours exist in this snapshot but the engine does not check them: no plan
    evaluated on it can be approved (no override)."""
    a, _ = tenants
    doc = demo_doc()
    doc["sites"][0] = {**doc["sites"][0], "open_min": 360}
    digest = activate(engines, a, doc)
    cookies = member(a, approval_limit_minor=LIMIT)
    view = analysed(client, engines, a, cookies, doc, digest, "an-uv-0001")
    r = approve(client, a, cookies, body(view, best(view), "dec-uv-0001"))
    assert r.status_code == 422 and code(r) == "UNVERIFIED_CONSTRAINTS", r.text
    codes = [c["code"] for c in r.json()["error"]["details"]["constraints"]]
    assert codes == ["SITE_OPENING_HOURS"]
    assert counts(engines, a) == NOTHING


# ------------------------------------------------------------------ atomicity and storage


@pytest.mark.parametrize("fail_at", ["audit", "outbox"])
def test_audit_or_outbox_failure_rolls_the_decision_back(
    client, ready, engines, monkeypatch, fail_at
):
    import app.platform.decision_store as ds

    def boom(*_a, **_k):
        raise RuntimeError(f"injected {fail_at} failure")

    monkeypatch.setattr(ds, "append_audit" if fail_at == "audit" else "uuid4", boom)
    a, cookies, view = ready["tenant"], ready["cookies"], ready["view"]
    with pytest.raises(RuntimeError, match="injected"):
        approve(client, a, cookies, body(view, best(view), "dec-fail-0001"))
    assert counts(engines, a) == NOTHING
    monkeypatch.undo()
    r = approve(client, a, cookies, body(view, best(view), "dec-fail-0001"))
    assert r.status_code == 201 and r.json()["sequence"] == 1


def test_decisions_are_append_only_tenant_isolated_and_tamper_evident(
    client, ready, engines, tenants
):
    a, b = tenants
    view, cookies = ready["view"], ready["cookies"]
    rec = approve(client, a, cookies, body(view, best(view), "dec-ro-0001")).json()
    app_engine, migrator = engines
    for sql in ("UPDATE decisions SET comment = 'x'", "DELETE FROM decisions"):
        with (
            pytest.raises(ProgrammingError, match="permission denied"),
            tenant_tx(app_engine, a) as conn,
        ):
            conn.execute(text(sql))
    with tenant_tx(app_engine, b) as conn:
        assert conn.execute(text("SELECT count(*) FROM decisions")).scalar_one() == 0
    assert DecisionStore(app_engine).list(b) == ([], None)

    # the owner role can still rewrite a row; the chain makes that visible
    with migrator.begin() as c:
        c.execute(text("UPDATE decisions SET comment = 'rewritten'"))
        c.execute(text('UPDATE audit_log SET data = data || \'{"plan_id": "P-X"}\''))
    assert DecisionStore(app_engine).verify_chain(a) == rec["sequence"]
    with tenant_tx(app_engine, a) as conn:
        assert verify_chain(conn, a) is not None


def test_decision_log_pages_newest_first(client, engines, tenants, member):
    """Three breakdowns of different vehicles on the 50-vehicle snapshot: disjoint claims,
    so all three are approved, each on its own snapshot revision."""
    a, _ = tenants
    doc = demo_doc("generated_s7_v50.v2.json")
    cookies = member(a, approval_limit_minor=10**9)
    digest = activate(engines, a, doc)
    legs = sorted(doc["legs"], key=lambda x: x["planned_dep"])
    picks = [legs[15], legs[25], legs[35]]
    ids = []
    for revision, leg in enumerate(picks, start=1):
        if revision > 1:  # one approved decision per snapshot: a new revision each round
            network = NetworkStore(engines[0])
            site = network.get(a, "sites", doc["sites"][0]["id"])
            network.replace(
                a,
                "sites",
                site.record_id,
                {**site.data, "name": f"site r{revision}"},
                expected_version=site.version,
            )
            snaps = SnapshotStore(engines[0])
            settings = CompileSettings.model_validate(
                {**{k: doc[k] for k in SETTINGS_KEYS}, "costs": doc["costs"], "revision": revision}
            )
            compiled = snaps.compile(a, settings)
            snaps.activate(a, compiled.snapshot.snapshot_uuid)
            digest = compiled.snapshot.content_hash
        view = analysed(
            client,
            engines,
            a,
            cookies,
            doc,
            digest,
            f"an-page-{revision:04d}",
            subject=leg["vehicle_id"],
            at=leg["planned_dep"] - 30,
            repair=120,
        )
        r = approve(client, a, cookies, body(view, best(view), f"dec-page-{revision:04d}"))
        assert r.status_code == 201, r.text
        ids.append(r.json()["decision_id"])
    first = client.get(url(a, "decisions") + "?limit=2", headers=cookies).json()
    assert [d["sequence"] for d in first["items"]] == [3, 2]
    rest = client.get(
        url(a, "decisions") + f"?limit=2&cursor={first['next_cursor']}", headers=cookies
    ).json()
    assert [d["sequence"] for d in rest["items"]] == [1] and rest["next_cursor"] is None
    assert rest["items"][0]["decision_id"] == ids[0]
    assert first["items"][1]["previous_record_hash"] == rest["items"][0]["record_hash"]
    bad = client.get(url(a, "decisions") + "?cursor=bm9wZQ", headers=cookies)
    assert bad.status_code == 422
    assert DecisionStore(engines[0]).verify_chain(a) is None


def new_revision(engines, tenant, doc, revision: int, site: str = "HUB-N") -> str:
    """An unrelated edit (site name), compiled and activated; returns the new hash."""
    network = NetworkStore(engines[0])
    current = network.get(tenant, "sites", site)
    network.replace(
        tenant,
        "sites",
        site,
        {**current.data, "name": f"renamed r{revision}"},
        expected_version=current.version,
    )
    snaps = SnapshotStore(engines[0])
    settings = CompileSettings.model_validate(
        {**{k: doc[k] for k in SETTINGS_KEYS}, "costs": doc["costs"], "revision": revision}
    )
    compiled = snaps.compile(tenant, settings)
    snaps.activate(tenant, compiled.snapshot.snapshot_uuid)
    return compiled.snapshot.content_hash


def test_an_approved_decision_claims_its_resources_across_snapshots(client, ready, engines):
    """Review finding: approve on S1, make an unrelated edit, activate S2, re-analyse the
    same breakdown: the new plan reaches the same vehicle and legs, so it is refused even
    though the snapshot changed (DECISION_CONFLICT)."""
    a, cookies, view = ready["tenant"], ready["cookies"], ready["view"]
    first = approve(client, a, cookies, body(view, best(view), "dec-claim-0001"))
    assert first.status_code == 201
    s2 = new_revision(engines, a, ready["doc"], 2)
    again = analysed(client, engines, a, cookies, ready["doc"], s2, "an-claim-0002")
    r = approve(client, a, cookies, body(again, best(again), "dec-claim-0002"))
    assert r.status_code == 409 and code(r) == "DECISION_CONFLICT", r.text
    details = r.json()["error"]["details"]
    assert details["decision_ids"] == [first.json()["decision_id"]]
    assert "vehicle:T-07" in details["resources"]
    assert counts(engines, a) == {"decisions": 1, "audit": 1, "outbox": 1}


def test_another_users_key_is_a_conflict_not_a_replay(client, ready, engines, member):
    a, cookies, view = ready["tenant"], ready["cookies"], ready["view"]
    payload = body(view, best(view), "dec-user-0001")
    assert approve(client, a, cookies, payload).status_code == 201
    other = member(a, approval_limit_minor=LIMIT)
    r = approve(client, a, other, payload)
    assert r.status_code == 409 and code(r) == "IDEMPOTENCY_CONFLICT"
    assert counts(engines, a)["decisions"] == 1


def test_only_recover_analyses_are_approvable(client, ready, engines):
    a, cookies, view = ready["tenant"], ready["cookies"], ready["view"]
    _, migrator = engines
    with migrator.begin() as c:
        c.execute(text("UPDATE analyses SET kind = 'robustness'"))
    r = approve(client, a, cookies, body(view, best(view), "dec-kind-0001"))
    assert r.status_code == 422 and code(r) == "ANALYSIS_KIND_NOT_APPROVABLE"
    assert counts(engines, a) == NOTHING


def test_scoped_approver_sees_a_change_count_not_record_ids(client, ready, engines, member):
    a, view = ready["tenant"], ready["view"]
    sites = [s["id"] for s in ready["doc"]["sites"]]
    scoped = member(a, approval_limit_minor=LIMIT, site_ids=sites)
    network = NetworkStore(engines[0])
    current = network.get(a, "drivers", ready["doc"]["drivers"][0]["id"])
    network.replace(
        a,
        "drivers",
        current.record_id,
        {**current.data, "name": "changed"},
        expected_version=current.version,
    )
    r = approve(client, a, scoped, body(view, best(view), "dec-scope-0001"))
    assert r.status_code == 409 and code(r) == "STALE_SNAPSHOT"
    assert r.json()["error"]["details"] == {"changed_count": 1}


def test_concurrent_activations_of_different_snapshots_end_with_one_active(engines, tenants):
    """Review finding (pre-existing): two activations of different snapshots used to race
    on snapshots_one_active (500). They now serialise; the last one wins."""
    a, _ = tenants
    doc = demo_doc()
    activate(engines, a, doc)
    snaps = SnapshotStore(engines[0])
    targets = []
    for revision in (2, 3):
        network = NetworkStore(engines[0])
        current = network.get(a, "sites", "HUB-N")
        network.replace(
            a,
            "sites",
            "HUB-N",
            {**current.data, "name": f"r{revision}"},
            expected_version=current.version,
        )
        settings = CompileSettings.model_validate(
            {**{k: doc[k] for k in SETTINGS_KEYS}, "costs": doc["costs"], "revision": revision}
        )
        targets.append(snaps.compile(a, settings).snapshot.snapshot_uuid)
    from app.platform.db import make_engine

    pools = [make_engine(engines[0].url.render_as_string(hide_password=False), pool_size=2)]
    try:
        stores = [SnapshotStore(pools[0]) for _ in targets]
        for _ in range(5):
            with ThreadPoolExecutor(2) as pool:
                list(pool.map(lambda x: x[0].activate(a, x[1]), zip(stores, targets, strict=True)))
            with tenant_tx(engines[0], a) as conn:
                assert (
                    conn.execute(text("SELECT count(*) FROM snapshots WHERE active")).scalar_one()
                    == 1
                )
            targets.reverse()
    finally:
        pools[0].dispose()


# ------------------------------------------------------------------ freshness of imported snapshots


def imported_like(engines, tenant, doc: dict) -> str:
    """What an import does (TEN-05): the uploaded document is stored as the snapshot, with the
    file's own watermark, and the records are written from it in the same transaction."""
    from app.domain.v2.snapshot import WorldSnapshotV2, content_hash

    snapshot = WorldSnapshotV2.model_validate({**doc, "tenant_id": str(tenant)})
    digest = content_hash(snapshot)
    snaps = SnapshotStore(engines[0])
    with tenant_tx(engines[0], tenant) as conn:
        for entity in ENTITIES:
            for item in getattr(snapshot, entity):
                data = item.model_dump(mode="json")
                rid = data.get("id") or f"{data['origin']}-{data['destination']}"
                conn.execute(
                    text(
                        "INSERT INTO network_records (tenant_id, entity, record_id, data, source)"
                        " VALUES (:t, :e, :r, CAST(:d AS jsonb), 'import')"
                    ),
                    {"t": tenant, "e": entity, "r": rid, "d": json.dumps(data)},
                )
        row, _ = SnapshotStore._insert(conn, tenant, snapshot, digest)
    snaps.activate(tenant, row.snapshot_uuid)
    return digest


def test_an_imported_snapshot_is_fresh_until_a_record_changes(client, engines, tenants, member):
    """The watermark stored with an imported snapshot is the file's, not the records' edit
    time. Freshness must still hold right after the import, and still catch any later edit,
    even one that is reverted."""
    a, _ = tenants
    doc = demo_doc()
    assert doc["watermarks"][0]["observed_at"] != "now"  # the file brings its own watermark
    digest = imported_like(engines, a, doc)
    cookies = member(a, approval_limit_minor=LIMIT)
    view = analysed(client, engines, a, cookies, doc, digest, "an-imp-0001")

    # an edit after the import, then reverted: still a change (it happened after the snapshot)
    network = NetworkStore(engines[0])
    current = network.get(a, "vehicles", "T-05")
    edited = network.replace(
        a,
        "vehicles",
        "T-05",
        {**current.data, "available_until": 400},
        expected_version=current.version,
    )
    r = approve(client, a, cookies, body(view, best(view), "dec-imp-0001"))
    assert r.status_code == 409 and code(r) == "STALE_SNAPSHOT"
    network.replace(a, "vehicles", "T-05", current.data, expected_version=edited.version)
    r = approve(client, a, cookies, body(view, best(view), "dec-imp-0002"))
    assert r.status_code == 409 and code(r) == "STALE_SNAPSHOT"
    assert r.json()["error"]["details"]["changed"] == [
        {"entity": "network", "id": "watermark", "change": "edited since compile"}
    ]
    assert counts(engines, a) == NOTHING


def test_an_imported_snapshot_can_be_approved_right_away(client, engines, tenants, member):
    a, _ = tenants
    doc = demo_doc()
    digest = imported_like(engines, a, doc)
    cookies = member(a, approval_limit_minor=LIMIT)
    view = analysed(client, engines, a, cookies, doc, digest, "an-imp-0002")
    r = approve(client, a, cookies, body(view, best(view), "dec-imp-0003"))
    assert r.status_code == 201, r.text
    assert r.json()["snapshot_hash"] == digest


def test_org_creator_limit_from_the_deployment_setting_is_exact_and_per_org(
    client, ready, engines, tenants, member
):
    """Issue #40 option (b), D-85: the creator's limit is exactly the configured amount, in the
    configured currency; absent = default deny; it applies only inside the created org."""
    from app.platform.identity_store import OrgStore

    a, b = tenants
    doc = ready["doc"]
    cost = best(ready["view"])["metrics"]["objective"]["amount_minor"]

    def creator(limit, currency="EUR", key="x"):
        cookies = member(b)  # a user who exists, with an ordinary membership elsewhere
        user = uuid.UUID(cookies["Cookie"].split("dev.", 1)[1])
        org = (
            OrgStore(engines[0])
            .create(user, f"Creator {key}", approval_limit_minor=limit, currency=currency)
            .org_id
        )
        digest = activate(engines, org, doc)
        view = analysed(client, engines, org, cookies, doc, digest, f"an-creator-{key}")
        assert best(view)["metrics"]["objective"]["amount_minor"] == cost  # same world, same plan
        return org, cookies, view

    org, cookies, view = creator(cost, key="exact")
    assert approve(client, org, cookies, body(view, best(view), "dec-c-exact")).status_code == 201

    for limit, currency, key in (
        (cost - 1, "EUR", "below"),
        (None, "EUR", "unset"),
        (cost * 100, "USD", "usd"),
    ):
        org2, cookies2, view2 = creator(limit, currency, key)
        r = approve(client, org2, cookies2, body(view2, best(view2), f"dec-c-{key}"))
        assert r.status_code == 403 and code(r) == "APPROVAL_LIMIT_EXCEEDED", (key, r.text)

    # the creator's limit does not travel: in tenant A (not a member) the org is not found,
    # and in tenant B, where the same user is an ordinary member without a limit, it is refused
    r = approve(client, a, cookies, body(ready["view"], best(ready["view"]), "dec-c-in-a"))
    assert r.status_code == 404
    digest_b = activate(engines, b, doc)
    view_b = analysed(
        client, engines, b, member(b, approval_limit_minor=LIMIT), doc, digest_b, "an-creator-b"
    )
    r = approve(client, b, cookies, body(view_b, best(view_b), "dec-c-in-b"))
    assert r.status_code == 403 and code(r) == "APPROVAL_LIMIT_EXCEEDED"
