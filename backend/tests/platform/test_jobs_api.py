"""HTTP tests for the PLT-03 job API and PLT-02 snapshot endpoints, through the real app, the
real identity seam (test-only dev cookie) and real PostgreSQL RLS as the app role."""

from __future__ import annotations

import json
import threading
import time
import uuid
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError
from sqlalchemy import text

from app.config import Settings, get_settings
from app.domain.v2.jobs import JobQueue
from app.jobs.store import JobStore
from app.jobs.worker import WorkerConfig, run_one
from app.main import create_app

DEMO = Path(__file__).resolve().parents[2] / "app/data/snapshots/demo_mini.v2.json"
ALL = [
    "analysis:run",
    "analysis:read",
    "snapshot:read",
    "snapshot:activate",
    "network:read",
    "network:write",
]


@pytest.fixture()
def make_client(pg_urls, engines, tenants, tmp_path):
    def build(**overrides) -> TestClient:
        values = {
            "trace_env": "test",
            "trace_db_path": str(tmp_path / "t.db"),
            "trace_feature_api_v2": True,
            "trace_database_url": pg_urls["app"],
            "trace_dev_auth": True,
            "trace_metrics_enabled": True,
            "trace_sse_poll_s": 0.05,
            "trace_sse_heartbeat_s": 0.2,
            "trace_sse_max_duration_s": 10,
            **overrides,
        }
        settings = Settings(_env_file=None, **values)
        app = create_app()
        app.dependency_overrides[get_settings] = lambda: settings
        return TestClient(app)

    return build


@pytest.fixture()
def client(make_client):
    return make_client()


@pytest.fixture()
def member(engines):
    """Creates a user with a membership in `tenant`; returns the test-only session cookie
    as a request header."""
    _, migrator = engines

    def add(tenant, permissions=ALL) -> dict[str, str]:
        user = uuid.uuid4()
        with migrator.begin() as c:
            c.execute(
                text(
                    "INSERT INTO users (id, oidc_issuer, oidc_subject) VALUES (:u, 'trace-dev', :s)"
                ),
                {"u": user, "s": str(user)},
            )
            c.execute(
                text(
                    "INSERT INTO memberships (id, tenant_id, user_id, permissions)"
                    " VALUES (:i, :t, :u, :p)"
                ),
                {"i": uuid.uuid4(), "t": tenant, "u": user, "p": list(permissions)},
            )
        return {"Cookie": f"trace_session=dev.{user}"}

    return add


def jobs_url(tenant, *rest: str) -> str:
    return "/api/v2/orgs/" + "/".join([str(tenant), "jobs", *rest])


def smoke(key: str, **payload) -> dict:
    return {"kind": "smoke.echo", "idempotency_key": key, "payload": payload}


def work(engines, n: int = 1) -> None:
    store = JobStore(engines[0])
    for _ in range(n):
        run_one(store, JobQueue.CPU, "w-test", WorkerConfig(lease_s=5))


def sse(response) -> list[dict]:
    """Parses an SSE body into records: {"id", "event", "data"} or {"comment"}."""
    records, current = [], {}
    for line in response.iter_lines():
        if line == "":
            if current:
                records.append(current)
            current = {}
        elif line.startswith(":"):
            records.append({"comment": line[1:].strip()})
        else:
            field, _, value = line.partition(": ")
            current[field] = value
    if current:
        records.append(current)
    return records


def event_ids(records) -> list[int]:
    return [int(r["id"]) for r in records if "id" in r]


# ------------------------------------------------------------------ create / replay / conflict


def test_create_replay_conflict(client, member, tenants):
    a, _ = tenants
    cookies = member(a)
    first = client.post(jobs_url(a), json=smoke("api-idem-01", message="x"), headers=cookies)
    assert first.status_code == 202, first.text
    job = first.json()
    assert job["status"] == "queued" and job["tenant_id"] == str(a) and job["queue"] == "cpu"
    replay = client.post(jobs_url(a), json=smoke("api-idem-01", message="x"), headers=cookies)
    assert replay.status_code == 200 and replay.json()["job_id"] == job["job_id"]
    conflict = client.post(jobs_url(a), json=smoke("api-idem-01", message="y"), headers=cookies)
    assert conflict.status_code == 409
    assert conflict.json()["error"]["code"] == "IDEMPOTENCY_CONFLICT"
    # defaults are part of the canonical payload: omitting a default is the same request
    explicit = smoke("api-idem-01", message="x", steps=2, step_ms=0)
    assert client.post(jobs_url(a), json=explicit, headers=cookies).status_code == 200


def test_request_validation(client, member, tenants):
    a, _ = tenants
    cookies = member(a)
    bad = [
        {"kind": "no.such.kind", "idempotency_key": "api-val-001"},
        {"kind": "smoke.echo", "idempotency_key": "short"},
        {"kind": "smoke.echo", "idempotency_key": "api-val-003", "max_attempts": 9},
        {"kind": "smoke.echo", "idempotency_key": "api-val-004", "extra": 1},
        smoke("api-val-005", steps="many"),
        smoke("api-val-006", fail="explode"),
    ]
    for body in bad:
        r = client.post(jobs_url(a), json=body, headers=cookies)
        assert r.status_code == 422, (body, r.text)
        assert r.json()["error"]["code"] == "VALIDATION_ERROR"


def test_kinds_without_a_handler_answer_501(client, member, tenants):
    a, _ = tenants
    r = client.post(
        jobs_url(a),
        json={"kind": "analysis.n1_scan", "idempotency_key": "api-n1-0001"},
        headers=member(a),
    )
    assert r.status_code == 501 and r.json()["error"]["details"] == {"kind": "analysis.n1_scan"}


def test_production_without_an_identity_adapter_refuses_every_request(make_client, member, tenants):
    a, _ = tenants
    client = make_client(trace_env="production", trace_dev_auth=False)
    # OIDC (TEN-02) does not exist yet: production answers 501 instead of letting anyone in,
    # even with a valid-looking dev cookie
    r = client.post(jobs_url(a), json=smoke("api-prod-01"), headers=member(a))
    assert r.status_code == 501 and r.json()["error"]["details"] == {"ticket": "TEN-02"}


def test_active_job_quota(make_client, member, tenants):
    a, b = tenants
    client = make_client(trace_job_max_active_per_tenant=2)
    ca, cb = member(a), member(b)
    assert client.post(jobs_url(a), json=smoke("quota-api-1"), headers=ca).status_code == 202
    assert client.post(jobs_url(a), json=smoke("quota-api-2"), headers=ca).status_code == 202
    r = client.post(jobs_url(a), json=smoke("quota-api-3"), headers=ca)
    assert r.status_code == 429 and r.json()["error"]["code"] == "RATE_LIMITED"
    assert client.post(jobs_url(b), json=smoke("quota-api-3"), headers=cb).status_code == 202


# ------------------------------------------------------------------ authentication / tenancy


def test_authentication_is_required_and_only_from_the_session_cookie(client, member, tenants):
    a, _ = tenants
    cookie = member(a)["Cookie"].split("=", 1)[1]
    url = jobs_url(a)
    assert client.post(url, json=smoke("auth-0001")).status_code == 401
    assert (
        client.post(url, json=smoke("auth-0002"), headers={"Cookie": "trace_session=x"}).status_code
        == 401
    )
    assert (
        client.post(
            url, json=smoke("auth-0003"), headers={"Cookie": "trace_session=dev.nope"}
        ).status_code
        == 401
    )
    # no query parameter and no header can carry an identity or choose a tenant
    assert client.post(url + f"?trace_session={cookie}", json=smoke("auth-0004")).status_code == 401
    r = client.post(
        url,
        json=smoke("auth-0005"),
        headers={"Authorization": f"Bearer {cookie}", "X-Tenant-ID": str(a)},
    )
    assert r.status_code == 401


def test_permissions_are_enforced(client, member, tenants):
    a, _ = tenants
    reader = member(a, ["analysis:read"])
    r = client.post(jobs_url(a), json=smoke("perm-0001"), headers=reader)
    assert r.status_code == 403 and r.json()["error"]["details"] == {"permission": "analysis:run"}
    runner = member(a, ["analysis:run"])  # may run analyses, but not compile snapshots
    body = {"kind": "snapshot.compile", "idempotency_key": "perm-0002", "payload": {}}
    r = client.post(jobs_url(a), json=body, headers=runner)
    assert r.status_code == 403 and r.json()["error"]["details"] == {
        "permission": "snapshot:activate"
    }


def test_another_tenant_sees_nothing(client, member, tenants):
    a, b = tenants
    ca, cb = member(a), member(b)
    job = client.post(jobs_url(a), json=smoke("cross-0001"), headers=ca).json()["job_id"]
    # tenant B's member, on tenant B's path: the job does not exist there
    for method, path in [
        ("GET", jobs_url(b, job)),
        ("POST", jobs_url(b, job, "cancel")),
        ("GET", jobs_url(b, job, "events")),
    ]:
        r = client.request(method, path, headers=cb)
        assert r.status_code == 404, (method, path)
    r = client.get(jobs_url(b, job, "events"), headers={**cb, "Accept": "text/event-stream"})
    assert r.status_code == 404
    # tenant B's member, on tenant A's path: not a member, so the organization "does not exist"
    for method, path in [
        ("GET", jobs_url(a, job)),
        ("POST", jobs_url(a, job, "cancel")),
        ("GET", jobs_url(a, job, "events")),
        ("POST", jobs_url(a)),
    ]:
        r = client.request(method, path, headers=cb, json=smoke("cross-0002"))
        assert r.status_code == 404, (method, path)
    # replaying A's idempotency key as B creates B's own job, never returns A's
    mine = client.post(jobs_url(b), json=smoke("cross-0001"), headers=cb)
    assert mine.status_code == 202 and mine.json()["job_id"] != job
    assert client.get(jobs_url(a, job), headers=ca).json()["status"] == "queued"
    for bad in ("not-a-uuid", str(uuid.uuid4())):
        assert client.get(f"/api/v2/orgs/{bad}/jobs/{job}", headers=ca).status_code == 404
        assert client.get(jobs_url(a, bad), headers=ca).status_code == 404


def test_database_not_configured_is_503(make_client, member, tenants):
    a, _ = tenants
    r = make_client(trace_database_url=None).post(jobs_url(a), json=smoke("nodb-0001"))
    assert r.status_code == 503 and r.json()["error"]["code"] == "DISABLED"


def test_dev_auth_cannot_be_enabled_in_production():
    with pytest.raises(ValidationError, match="test-only identity"):
        Settings(_env_file=None, trace_env="production", trace_dev_auth=True)


# ------------------------------------------------------------------ get / cancel / events JSON


def test_lifecycle_get_cancel_and_events(client, member, tenants, engines):
    a, _ = tenants
    cookies = member(a)
    queued = client.post(jobs_url(a), json=smoke("life-0001"), headers=cookies).json()["job_id"]
    first = client.post(jobs_url(a, queued, "cancel"), headers=cookies)
    again = client.post(jobs_url(a, queued, "cancel"), headers=cookies)
    assert first.status_code == again.status_code == 202
    assert first.json()["status"] == again.json()["status"] == "cancelled"

    done = client.post(jobs_url(a), json=smoke("life-0002", steps=2, message="m"), headers=cookies)
    job = done.json()["job_id"]
    work(engines)
    view = client.get(jobs_url(a, job), headers=cookies).json()
    assert view["status"] == "succeeded" and view["result"]["echo"] == "m"
    r = client.post(jobs_url(a, job, "cancel"), headers=cookies)
    assert r.status_code == 409 and r.json()["error"]["code"] == "JOB_FINISHED"
    events = client.get(jobs_url(a, job, "events"), headers=cookies).json()
    assert [e["type"] for e in events] == ["QUEUED", "STARTED", "PROGRESS", "PROGRESS", "SUCCEEDED"]
    later = client.get(jobs_url(a, job, "events") + "?after_seq=3&limit=1", headers=cookies).json()
    assert [e["seq"] for e in later] == [4]


# ------------------------------------------------------------------ SSE


def test_sse_replays_a_finished_job_and_closes(client, member, tenants, engines):
    a, _ = tenants
    cookies = member(a)
    job = client.post(jobs_url(a), json=smoke("sse-done-01", steps=2), headers=cookies).json()
    work(engines)
    headers = {"Accept": "text/event-stream"}
    with client.stream(
        "GET", jobs_url(a, job["job_id"], "events"), headers={**cookies, **headers}
    ) as r:
        assert r.status_code == 200 and r.headers["content-type"].startswith("text/event-stream")
        records = sse(r)
    assert event_ids(records) == [1, 2, 3, 4, 5]
    assert json.loads(records[-1]["data"])["type"] == "SUCCEEDED"
    assert all(rec.get("event", "job") == "job" for rec in records if "id" in rec)
    with client.stream(
        "GET",
        jobs_url(a, job["job_id"], "events"),
        headers={**cookies, **headers, "Last-Event-ID": "3"},
    ) as r:
        assert event_ids(sse(r)) == [4, 5]


def test_sse_live_stream_loses_nothing_between_replay_and_live(client, member, tenants, engines):
    a, _ = tenants
    cookies = member(a)
    job = client.post(
        jobs_url(a), json=smoke("sse-live-01", steps=6, step_ms=150), headers=cookies
    ).json()["job_id"]
    worker = threading.Timer(0.3, work, args=(engines,))
    worker.start()
    with client.stream(
        "GET", jobs_url(a, job, "events"), headers={**cookies, "Accept": "text/event-stream"}
    ) as r:
        records = sse(r)
    worker.join()
    ids = event_ids(records)
    # QUEUED, STARTED, 6 x PROGRESS, SUCCEEDED: contiguous, in order, each exactly once
    assert ids == list(range(1, 10))
    assert json.loads(records[-1]["data"])["type"] == "SUCCEEDED"


def test_sse_resume_after_a_dropped_connection_mid_job(client, member, tenants, engines):
    a, _ = tenants
    cookies = member(a)
    job = client.post(
        jobs_url(a), json=smoke("sse-drop-01", steps=4, step_ms=200), headers=cookies
    ).json()["job_id"]
    worker = threading.Thread(target=work, args=(engines,))
    worker.start()
    seen: list[int] = []
    headers = {"Accept": "text/event-stream"}
    with client.stream("GET", jobs_url(a, job, "events"), headers={**cookies, **headers}) as r:
        for line in r.iter_lines():
            if line.startswith("id: "):
                seen.append(int(line[4:]))
                if len(seen) == 3:
                    break  # the client drops the connection mid-job
    with client.stream(
        "GET",
        jobs_url(a, job, "events"),
        headers={**cookies, **headers, "Last-Event-ID": str(seen[-1])},
    ) as r:
        seen += event_ids(sse(r))
    worker.join()
    assert seen == list(range(1, 8))  # QUEUED STARTED 4xPROGRESS SUCCEEDED, no gap, no repeat


def test_sse_heartbeats_while_idle_and_closes_at_the_maximum_duration(make_client, member, tenants):
    a, _ = tenants
    client = make_client(trace_sse_heartbeat_s=0.1, trace_sse_max_duration_s=0.6)
    cookies = member(a)
    job = client.post(jobs_url(a), json=smoke("sse-idle-01"), headers=cookies).json()["job_id"]
    started = time.monotonic()
    with client.stream(
        "GET", jobs_url(a, job, "events"), headers={**cookies, "Accept": "text/event-stream"}
    ) as r:
        records = sse(r)
    elapsed = time.monotonic() - started
    assert event_ids(records) == [1]  # QUEUED; nobody works on it
    assert sum(1 for rec in records if rec.get("comment") == "keep-alive") >= 3
    assert 0.5 <= elapsed < 3  # closed by the server: the client reconnects with Last-Event-ID


def test_sse_stream_limits(make_client, member, tenants):
    from app.api.v2.jobs_api import STREAMS

    a, _ = tenants
    client = make_client(trace_sse_max_streams_per_tenant=1, trace_sse_max_duration_s=1)
    cookies = member(a)
    job = client.post(jobs_url(a), json=smoke("sse-cap-001"), headers=cookies).json()["job_id"]
    headers = {"Accept": "text/event-stream"}
    url = jobs_url(a, job, "events")
    with client.stream("GET", url, headers={**cookies, **headers}) as first:
        assert first.status_code == 200
        second = client.get(url, headers={**cookies, **headers})
        assert second.status_code == 429
        sse(first)
    assert STREAMS.total == 0  # released when the stream ended
    with client.stream("GET", url, headers={**cookies, **headers}) as again:
        assert again.status_code == 200


def test_sse_rejects_a_malformed_last_event_id(client, member, tenants):
    a, _ = tenants
    cookies = member(a)
    job = client.post(jobs_url(a), json=smoke("sse-bad-001"), headers=cookies).json()["job_id"]
    r = client.get(
        jobs_url(a, job, "events"),
        headers={**cookies, "Accept": "text/event-stream", "Last-Event-ID": "abc"},
    )
    assert r.status_code == 422


# ------------------------------------------------------------------ snapshots (PLT-02)


def test_snapshot_endpoints(client, member, tenants, engines):
    from app.platform.network_store import NetworkStore

    a, b = tenants
    ca, cb = member(a), member(b)
    snaps = f"/api/v2/orgs/{a}/snapshots"
    r = client.post(snaps, json={"idempotency_key": "snap-api-01"}, headers=ca)
    assert r.status_code == 409 and r.json()["error"]["code"] == "NO_BASELINE_SNAPSHOT"

    doc = json.loads(DEMO.read_text())
    network = NetworkStore(engines[0])
    for entity in ("sites", "lanes", "vehicles", "drivers", "legs", "shipments"):
        for item in doc[entity]:
            rid = item.get("id") or f"{item['origin']}-{item['destination']}"
            network.create(a, entity, rid, item)
    settings = {
        k: doc[k]
        for k in (
            "snapshot_id",
            "revision",
            "name",
            "epoch",
            "horizon_min",
            "synthetic",
            "rules",
            "costs",
        )
    }
    first = client.post(
        jobs_url(a),
        json={
            "kind": "snapshot.compile",
            "idempotency_key": "snap-api-02",
            "payload": {"settings": settings},
        },
        headers=ca,
    )
    assert first.status_code == 202, first.text
    work(engines)
    result = client.get(jobs_url(a, first.json()["job_id"]), headers=ca).json()["result"]
    assert result["valid"] and result["created"]

    page = client.get(snaps, headers=ca).json()
    assert [i["snapshot_uuid"] for i in page["items"]] == [result["snapshot_uuid"]]
    assert page["next_cursor"] is None and page["items"][0]["active"] is False
    body = client.get(f"{snaps}/{result['snapshot_uuid']}", headers=ca).json()
    assert body["snapshot_id"] == doc["snapshot_id"] and len(body["legs"]) == len(doc["legs"])

    again = client.post(snaps, json={"idempotency_key": "snap-api-03"}, headers=ca)
    assert again.status_code == 202 and again.json()["kind"] == "snapshot.compile"
    assert (
        client.post(snaps, json={"idempotency_key": "snap-api-03"}, headers=ca).status_code == 200
    )
    work(engines)
    rerun = client.get(jobs_url(a, again.json()["job_id"]), headers=ca).json()["result"]
    assert rerun["content_hash"] == result["content_hash"] and not rerun["created"]

    assert client.get(f"/api/v2/orgs/{b}/snapshots", headers=cb).json()["items"] == []
    assert (
        client.get(f"/api/v2/orgs/{b}/snapshots/{result['snapshot_uuid']}", headers=cb).status_code
        == 404
    )
    assert client.get(f"{snaps}/{result['snapshot_uuid']}", headers=cb).status_code == 404
    assert client.get(snaps + "?cursor=%%%", headers=ca).status_code == 422
    # a job of tenant B cannot point at tenant A's snapshot, even with the right hash
    r = client.post(
        jobs_url(b), json=smoke("snap-api-04", snapshot_hash=result["content_hash"]), headers=cb
    )
    assert r.status_code == 404


def test_metrics_have_bounded_labels(client, member, tenants):
    a, b = tenants
    client.post(jobs_url(a), json=smoke("metrics-0001"), headers=member(a))
    client.post(jobs_url(b), json=smoke("metrics-0002"), headers=member(b))
    text_ = client.get("/metrics").text
    assert 'trace_jobs{queue="cpu",status="queued"} 2' in text_
    assert "trace_sse_streams 0" in text_
    assert str(a) not in text_ and str(b) not in text_
    assert 'route="/api/v2/orgs/{org_id}/jobs"' in text_  # templates, never raw ids
