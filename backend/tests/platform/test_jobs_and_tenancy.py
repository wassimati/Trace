"""Platform reference tests: durable jobs (claim -> execute -> persist -> progress) and tenant
isolation under forced row-level security, as the non-owner app role."""

from __future__ import annotations

import uuid

import pytest
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError

from app.domain.v2.jobs import JobKind, JobQueue, JobRequest, JobStatus
from app.jobs.store import JobStore
from app.jobs.worker import run_one
from app.platform.db import system_tx, tenant_tx
from app.platform.errors import LeaseLost

TENANT_TABLES = ("memberships", "snapshots", "jobs", "job_events", "outbox", "audit_log")


def req(key: str, **payload) -> JobRequest:
    return JobRequest(kind=JobKind.SMOKE_ECHO, idempotency_key=key, payload=payload)


def test_smoke_job_claim_execute_persist_progress(engines, tenants):
    app, _ = engines
    a, _ = tenants
    store = JobStore(app)
    job, created = store.enqueue(a, req("smoke-0001", message="hello", steps=2))
    assert created and job.status == JobStatus.QUEUED and job.queue == JobQueue.CPU
    assert run_one(store, JobQueue.CPU, "w1")
    done = store.get(a, job.job_id)
    assert done.status == JobStatus.SUCCEEDED and done.result == {
        "schema": "smoke.echo/1",
        "echo": "hello",
        "steps": 2,
    }
    assert done.progress == 1.0 and done.attempt == 1
    events = store.events(a, job.job_id)
    assert [e.type.value for e in events] == [
        "QUEUED",
        "STARTED",
        "PROGRESS",
        "PROGRESS",
        "SUCCEEDED",
    ]
    assert [e.seq for e in events] == [1, 2, 3, 4, 5] and done.last_event_seq == 5
    assert [e.seq for e in store.events(a, job.job_id, after_seq=3)] == [4, 5]  # SSE resume
    with tenant_tx(app, a) as c:
        topics = c.execute(text("SELECT topic FROM outbox")).scalars().all()
    assert topics == ["job.completed"]
    assert not run_one(store, JobQueue.CPU, "w1")  # nothing left


def test_idempotency_key_is_scoped_to_the_tenant(engines, tenants):
    store = JobStore(engines[0])
    a, b = tenants
    first, created = store.enqueue(a, req("same-key-01"))
    again, created_again = store.enqueue(a, req("same-key-01"))
    other, created_other = store.enqueue(b, req("same-key-01"))
    assert created and not created_again and again.job_id == first.job_id
    assert created_other and other.job_id != first.job_id


def test_tenant_cannot_read_or_cancel_another_tenants_job(engines, tenants):
    app, _ = engines
    a, b = tenants
    store = JobStore(app)
    job, _ = store.enqueue(a, req("private-01"))
    assert store.get(b, job.job_id) is None  # IDOR: indistinguishable from missing
    assert store.events(b, job.job_id) is None
    assert store.request_cancel(b, job.job_id) is None
    assert store.get(a, job.job_id).status == JobStatus.QUEUED


def test_missing_tenant_context_fails_closed(engines, tenants):
    app, _ = engines
    a, _ = tenants
    JobStore(app).enqueue(a, req("closed-01"))
    with system_tx(app) as c:
        for table in TENANT_TABLES:
            assert c.execute(text(f"SELECT count(*) FROM {table}")).scalar_one() == 0, table


def test_writes_with_a_foreign_tenant_id_are_rejected(engines, tenants):
    app, _ = engines
    a, b = tenants
    with pytest.raises(DBAPIError, match="row-level security"), tenant_tx(app, a) as c:
        c.execute(
            text(
                "INSERT INTO jobs (id, tenant_id, kind, queue, idempotency_key)"
                " VALUES (:i, :t, 'smoke.echo', 'cpu', 'forged-key-01')"
            ),
            {"i": uuid.uuid4(), "t": b},
        )


def test_pooled_connection_does_not_leak_tenant_context(engines, tenants):
    app, _ = engines  # pool_size=1: the next transaction reuses the same connection
    a, _ = tenants
    JobStore(app).enqueue(a, req("leak-0001"))
    with tenant_tx(app, a) as c:
        assert c.execute(text("SELECT count(*) FROM jobs")).scalar_one() == 1
    with system_tx(app) as c:
        assert c.execute(text("SELECT current_setting('app.tenant_id', true)")).scalar_one() in (
            "",
            None,
        )
        assert c.execute(text("SELECT count(*) FROM jobs")).scalar_one() == 0


def test_app_role_cannot_bypass_rls_or_rewrite_audit(engines, tenants):
    app, migrator = engines
    a, _ = tenants
    with app.connect() as c:
        assert (
            c.execute(
                text("SELECT rolbypassrls FROM pg_roles WHERE rolname = current_user")
            ).scalar_one()
            is False
        )
    with pytest.raises(DBAPIError), app.begin() as c:
        c.execute(text("SET LOCAL row_security = off"))
        c.execute(text("SELECT count(*) FROM jobs"))
    with tenant_tx(app, a) as c:
        c.execute(
            text(
                "INSERT INTO audit_log (tenant_id, actor, action, subject, hash)"
                " VALUES (:t, 'u', 'x', 's', 'h')"
            ),
            {"t": a},
        )
    for stmt in ("UPDATE audit_log SET action = 'y'", "DELETE FROM audit_log"):
        with pytest.raises(DBAPIError, match="permission denied"), tenant_tx(app, a) as c:
            c.execute(text(stmt))
    with migrator.connect() as c:
        rows = c.execute(
            text(
                "SELECT relname, relrowsecurity, relforcerowsecurity FROM pg_class"
                " WHERE relname = ANY(:t)"
            ),
            {"t": list(TENANT_TABLES)},
        ).all()
    assert {r.relname for r in rows} == set(TENANT_TABLES)
    assert all(r.relrowsecurity and r.relforcerowsecurity for r in rows)


def test_snapshots_are_immutable(engines, tenants):
    app, _ = engines
    a, _ = tenants
    sid = uuid.uuid4()
    h = "sha256:" + "0" * 64
    with tenant_tx(app, a) as c:
        c.execute(
            text(
                "INSERT INTO snapshots (id, tenant_id, snapshot_id, revision, content_hash, body)"
                " VALUES (:i, :t, 'net', 1, :h, '{}'::jsonb)"
            ),
            {"i": sid, "t": a, "h": h},
        )
        c.execute(text("UPDATE snapshots SET active = true WHERE id = :i"), {"i": sid})  # allowed
    with pytest.raises(DBAPIError, match="immutable"), tenant_tx(app, a) as c:
        c.execute(text("UPDATE snapshots SET body = '{\"x\": 1}'::jsonb WHERE id = :i"), {"i": sid})


def test_expired_lease_is_recovered_and_the_old_worker_is_fenced_out(engines, tenants):
    app, migrator = engines
    a, _ = tenants
    store = JobStore(app)
    job, _ = store.enqueue(a, req("fence-0001"))
    first = store.claim(JobQueue.CPU, "w-old")
    with migrator.begin() as c:  # simulate a dead worker: its lease is in the past
        c.execute(text("UPDATE jobs SET lease_expires_at = now() - interval '1 minute'"))
    assert store.requeue_expired() == 1
    with migrator.begin() as c:
        c.execute(text("UPDATE jobs SET run_after = now()"))  # skip the retry backoff
    second = store.claim(JobQueue.CPU, "w-new")
    assert second.job_id == first.job_id and second.fencing_token > first.fencing_token
    with pytest.raises(LeaseLost):
        store.succeed(first, {"stale": True})
    store.succeed(second, {"ok": True})
    view = store.get(a, job.job_id)
    assert view.status == JobStatus.SUCCEEDED and view.result == {"ok": True} and view.attempt == 2


def test_retries_are_bounded(engines, tenants):
    app, migrator = engines
    a, _ = tenants
    store = JobStore(app)
    job, _ = store.enqueue(
        a,
        JobRequest(
            kind=JobKind.SMOKE_ECHO,
            idempotency_key="fail-0001",
            payload={"fail": "retryable", "steps": 1},
            max_attempts=2,
        ),
    )
    for _ in range(2):
        with migrator.begin() as c:
            c.execute(text("UPDATE jobs SET run_after = now()"))
        assert run_one(store, JobQueue.CPU, "w1")
    view = store.get(a, job.job_id)
    assert view.status == JobStatus.FAILED and view.attempt == 2 and view.error_code == "TRANSIENT"
    with migrator.begin() as c:
        c.execute(text("UPDATE jobs SET run_after = now()"))
    assert not run_one(store, JobQueue.CPU, "w1")


def test_cooperative_cancellation(engines, tenants):
    app, _ = engines
    a, _ = tenants
    store = JobStore(app)
    queued, _ = store.enqueue(a, req("cancel-q-01"))
    assert store.request_cancel(a, queued.job_id).status == JobStatus.CANCELLED
    running, _ = store.enqueue(a, req("cancel-r-01", steps=3))
    claim = store.claim(JobQueue.CPU, "w1")
    assert claim.job_id == running.job_id
    store.request_cancel(a, running.job_id)
    assert store.progress(claim, 0.5) is False  # handler sees the request at its next step
    store.cancelled(claim)
    assert store.get(a, running.job_id).status == JobStatus.CANCELLED


def test_unknown_job_kind_fails_explicitly(engines, tenants):
    app, _ = engines
    a, _ = tenants
    store = JobStore(app)
    job, _ = store.enqueue(
        # robustness has no computation registered (RES-04); n1_scan is wired since RES-02
        a,
        JobRequest(kind=JobKind.ANALYSIS_ROBUSTNESS, idempotency_key="robustness-01"),
    )
    assert run_one(store, JobQueue.CPU, "w1")
    view = store.get(a, job.job_id)
    assert view.status == JobStatus.FAILED and view.error_code == "NOT_IMPLEMENTED"


def test_migration_downgrade_and_upgrade_round_trip(pg_urls):
    from alembic import command

    command.downgrade(pg_urls["cfg"], "base")
    command.upgrade(pg_urls["cfg"], "head")
