"""PLT-06 on real PostgreSQL: queue gauges read at scrape time (correct across processes),
the per-kind / lease seam, worker-process metrics over HTTP and analysis.recover timing.

Labels must never carry tenant, job or user identifiers."""

from __future__ import annotations

import os
import socket
import subprocess
import sys
import time
from pathlib import Path

import pytest
from sqlalchemy import text

from app.domain.v2.jobs import JobKind, JobQueue, JobRequest, JobStatus
from app.jobs.metrics import WORKER
from app.jobs.store import JobStore
from app.jobs.worker import WorkerConfig, run_one

BACKEND = Path(__file__).resolve().parents[2]

# The SECURITY DEFINER function PLT-06 needs for per-kind counts and expired leases. It is NOT
# part of the migrations yet (a migration is the coordinator's call; see
# docs/observability/METRICS.md). The test creates it as the migration role, exactly as the
# proposed migration would, to prove the code path, and drops it afterwards.
PROPOSED_TRACE_JOB_METRICS = """
CREATE FUNCTION trace_job_metrics()
RETURNS TABLE (queue text, kind text, status text, jobs bigint,
               oldest_queued_s double precision, oldest_ready_s double precision,
               expired_leases bigint)
LANGUAGE sql SECURITY DEFINER STABLE SET search_path = public, pg_temp AS $$
    SELECT j.queue, j.kind, j.status, count(*),
           max(CASE WHEN j.status = 'queued'
                    THEN extract(epoch FROM now() - j.created_at) END),
           max(CASE WHEN j.status = 'queued' AND j.run_after <= now()
                    THEN extract(epoch FROM now() - GREATEST(j.created_at, j.run_after)) END),
           count(*) FILTER (WHERE j.status = 'running' AND j.lease_expires_at < now())
      FROM jobs j GROUP BY j.queue, j.kind, j.status
$$;
REVOKE ALL ON FUNCTION trace_job_metrics() FROM PUBLIC;
GRANT EXECUTE ON FUNCTION trace_job_metrics() TO trace_app;
"""


def smoke(key: str, **payload) -> JobRequest:
    return JobRequest(kind=JobKind.SMOKE_ECHO, idempotency_key=key, payload=payload)


def value(metrics: str, sample: str) -> float | None:
    for line in metrics.splitlines():
        if line.startswith(sample + " "):
            return float(line.rsplit(" ", 1)[1])
    return None


def no_identifiers(metrics: str, *ids) -> None:
    for i in ids:
        assert str(i) not in metrics, f"identifier {i} leaked into /metrics"


def test_queue_gauges_follow_the_database(client, engines, tenants, member):
    a, b = tenants
    store = JobStore(engines[0])
    ja, _ = store.enqueue(a, smoke("obs-a-0001"))
    jb, _ = store.enqueue(b, smoke("obs-b-0001"))
    m = client.get("/metrics").text
    assert value(m, 'trace_jobs{queue="cpu",status="queued"}') == 2
    assert value(m, 'trace_job_oldest_queued_seconds{queue="cpu"}') >= 0
    assert value(m, "trace_job_metrics_up") == 1
    assert value(m, "trace_job_detail_metrics_available") == 0  # migration not applied
    assert "trace_jobs_by_kind" not in m and "trace_job_expired_leases" not in m
    assert value(m, 'trace_db_pool_connections{state="size"}') >= 1

    # claimed by "another process": the API sees it because the gauge comes from PostgreSQL
    claim = store.claim(JobQueue.CPU, "elsewhere", lease_seconds=30)
    m = client.get("/metrics").text
    assert value(m, 'trace_jobs{queue="cpu",status="queued"}') == 1
    assert value(m, 'trace_jobs{queue="cpu",status="running"}') == 1

    store.succeed(claim, {"ok": True})
    m = client.get("/metrics").text
    assert value(m, 'trace_jobs{queue="cpu",status="succeeded"}') == 1
    assert value(m, 'trace_jobs{queue="cpu",status="running"}') is None
    no_identifiers(m, a, b, ja.job_id, jb.job_id, claim.job_id)


def test_scrape_survives_a_database_outage(make_client, tenants):
    c = make_client(trace_database_url="postgresql+psycopg://nobody:x@127.0.0.1:1/none")
    r = c.get("/metrics")
    assert r.status_code == 200
    assert "trace_job_metrics_up 0" in r.text and "trace_sse_streams 0" in r.text


@pytest.fixture()
def detail_function(engines):
    _, migrator = engines
    with migrator.begin() as c:
        c.execute(text(PROPOSED_TRACE_JOB_METRICS))
    yield
    with migrator.begin() as c:
        c.execute(text("DROP FUNCTION trace_job_metrics()"))


def test_per_kind_and_expired_lease_gauges(client, engines, tenants, detail_function):
    a, b = tenants
    store = JobStore(engines[0])
    store.enqueue(a, smoke("obs-kind-0001"))
    store.enqueue(b, smoke("obs-kind-0002"))
    claim = store.claim(JobQueue.CPU, "dead-worker", lease_seconds=1)
    time.sleep(1.3)  # the lease expires; no reaper has run yet
    m = client.get("/metrics").text
    assert value(m, "trace_job_detail_metrics_available") == 1
    assert value(m, 'trace_jobs_by_kind{kind="smoke.echo",queue="cpu",status="queued"}') == 1
    assert value(m, 'trace_jobs_by_kind{kind="smoke.echo",queue="cpu",status="running"}') == 1
    assert value(m, 'trace_jobs{queue="cpu",status="running"}') == 1  # same series as before
    assert value(m, 'trace_job_expired_leases{queue="cpu"}') == 1
    assert value(m, 'trace_job_oldest_ready_seconds{queue="cpu"}') >= 1.0
    no_identifiers(m, a, b, claim.job_id, "dead-worker")

    assert store.requeue_expired() == 1  # a reaper recovers it: the gauge drops
    m = client.get("/metrics").text
    assert value(m, 'trace_job_expired_leases{queue="cpu"}') == 0
    # back in the queue with backoff: queued, but not claimable yet
    assert value(m, 'trace_jobs{queue="cpu",status="queued"}') == 2


def test_unknown_kind_in_the_database_is_reported_as_other(
    client, engines, tenants, detail_function
):
    a, _ = tenants
    _, migrator = engines
    with migrator.begin() as c:
        c.execute(
            text(
                "INSERT INTO jobs (id, tenant_id, kind, queue, idempotency_key)"
                " VALUES (gen_random_uuid(), :t, 'tenant-secret-kind', 'cpu', 'obs-other-01')"
            ),
            {"t": a},
        )
    m = client.get("/metrics").text
    assert value(m, 'trace_jobs_by_kind{kind="other",queue="cpu",status="queued"}') == 1
    assert "tenant-secret-kind" not in m


def test_in_process_worker_metrics_and_recover_handler_counters(engines, tenants):
    a, _ = tenants
    store = JobStore(engines[0])
    store.enqueue(a, smoke("obs-run-0001", steps=1))
    store.enqueue(a, smoke("obs-run-0002", steps=1, fail="permanent"))
    store.enqueue(a, smoke("obs-run-0003", steps=1, fail="retryable"))
    before = {
        o: WORKER.finished.value(queue="cpu", kind="smoke.echo", outcome=o)
        for o in ("succeeded", "failed", "retried")
    }
    claims = WORKER.claims.value(queue="cpu", kind="smoke.echo")
    waits = WORKER.queue_wait.count(queue="cpu", kind="smoke.echo")
    WORKER.enabled = True
    try:
        for _ in range(3):
            assert run_one(store, JobQueue.CPU, "w-obs", WorkerConfig(lease_s=5))
    finally:
        WORKER.enabled = False
    assert WORKER.claims.value(queue="cpu", kind="smoke.echo") == claims + 3
    assert WORKER.queue_wait.count(queue="cpu", kind="smoke.echo") == waits + 3
    for outcome in ("succeeded", "failed", "retried"):
        got = WORKER.finished.value(queue="cpu", kind="smoke.echo", outcome=outcome)
        assert got == before[outcome] + 1, outcome
    text_ = WORKER.render()
    no_identifiers(text_, a, "w-obs", "INJECTED", "TRANSIENT")


def test_recover_analysis_records_its_duration(client, engines, tenants, member):
    from tests.platform.test_analyses import activate, analyse, demo_doc, draft, report

    a, _ = tenants
    doc = demo_doc()
    digest = activate(engines, a, doc)
    cookies = member(a)
    incident = report(client, a, cookies, draft(doc), key="obs-inc-0001").json()
    before = WORKER.recover_seconds.count(result="feasible_found")
    evaluations = WORKER.engine_evaluations.value()
    r = analyse(client, a, cookies, incident["incident_uuid"], digest, "obs-an-0001")
    assert r.status_code == 202, r.text
    assert run_one(JobStore(engines[0]), JobQueue.CPU, "w-obs", WorkerConfig(lease_s=10))
    job = r.json()["job"]
    view = JobStore(engines[0]).get(a, job["job_id"])
    assert view.status == JobStatus.SUCCEEDED
    assert WORKER.recover_seconds.count(result="feasible_found") == before + 1
    used = view.result["search"]["evaluations_used"]
    assert WORKER.engine_evaluations.value() == evaluations + used
    assert 'trace_analysis_recover_seconds_count{result="feasible_found"}' in WORKER.render()


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def scrape(port: int, token: str | None) -> tuple[int, str]:
    import urllib.error
    import urllib.request

    req = urllib.request.Request(f"http://127.0.0.1:{port}/metrics")
    if token:
        req.add_header("Authorization", f"Bearer {token}")
    try:
        with urllib.request.urlopen(req, timeout=5) as r:
            return r.status, r.read().decode()
    except urllib.error.HTTPError as e:
        return e.code, ""
    except OSError:
        return 0, ""


def test_worker_process_exposes_its_own_metrics(pg_urls, engines, tenants):
    a, _ = tenants
    store = JobStore(engines[0])
    job, _ = store.enqueue(a, smoke("obs-proc-0001", steps=3, step_ms=300))
    port = free_port()
    env = {
        **os.environ,
        "TRACE_DATABASE_URL": pg_urls["app"],
        "TRACE_ENV": "test",
        "PYTHONPATH": str(BACKEND),
        "TRACE_WORKER_METRICS_PORT": str(port),
        "TRACE_METRICS_TOKEN": "worker-test-token",
    }
    proc = subprocess.Popen(
        [
            sys.executable,
            "-m",
            "app.jobs.worker",
            "--queue",
            "cpu",
            "--poll",
            "0.1",
            "--lease",
            "1",
        ],
        cwd=BACKEND,
        env=env,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
    )
    try:
        deadline = time.monotonic() + 30
        while store.get(a, job.job_id).status != JobStatus.SUCCEEDED:
            assert time.monotonic() < deadline, "job did not finish"
            time.sleep(0.1)
        assert scrape(port, None)[0] == 401
        status, m = 0, ""
        while time.monotonic() < deadline:
            status, m = scrape(port, "worker-test-token")
            if 'outcome="succeeded"' in m:
                break
            time.sleep(0.1)
        assert status == 200
        assert value(m, 'trace_worker_claims_total{queue="cpu",kind="smoke.echo"}') == 1
        assert (
            value(
                m,
                'trace_worker_jobs_finished_total{queue="cpu",kind="smoke.echo",outcome="succeeded"}',
            )
            == 1
        )
        assert (
            value(m, 'trace_worker_job_duration_seconds_count{queue="cpu",kind="smoke.echo"}') == 1
        )
        assert value(m, 'trace_worker_queue_wait_seconds_count{queue="cpu",kind="smoke.echo"}') == 1
        assert value(m, 'trace_worker_heartbeats_total{queue="cpu",result="ok"}') >= 1
        assert value(m, 'trace_worker_busy{queue="cpu"}') == 0
        assert value(m, 'trace_worker_last_poll_timestamp_seconds{queue="cpu"}') > 1e9
        assert value(m, 'trace_db_pool_connections{state="size"}') == 2
        no_identifiers(m, a, job.job_id, socket.gethostname())
    finally:
        proc.terminate()
        out, _ = proc.communicate(timeout=15)
    assert "worker-test-token" not in out  # the token is never logged
    assert '"auth": true' in out
