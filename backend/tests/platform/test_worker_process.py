"""Real worker processes (`python -m app.jobs.worker`): crash recovery after SIGKILL and
graceful shutdown on SIGTERM. Slow-ish (a few seconds) because leases must really expire."""

from __future__ import annotations

import os
import signal
import subprocess
import sys
import time
from pathlib import Path

from app.domain.v2.jobs import JobKind, JobRequest, JobStatus
from app.jobs.store import JobStore

BACKEND = Path(__file__).resolve().parents[2]


def start_worker(app_url: str, *extra: str) -> subprocess.Popen:
    env = {
        **os.environ,
        "TRACE_DATABASE_URL": app_url,
        "TRACE_ENV": "test",
        "PYTHONPATH": str(BACKEND),
    }
    return subprocess.Popen(
        [sys.executable, "-m", "app.jobs.worker", "--queue", "cpu", "--poll", "0.1", *extra],
        cwd=BACKEND,
        env=env,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
    )


def wait_for(predicate, timeout: float) -> bool:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if predicate():
            return True
        time.sleep(0.05)
    return False


def long_job(store: JobStore, tenant, key: str):
    request = JobRequest(
        kind=JobKind.SMOKE_ECHO,
        idempotency_key=key,
        payload={"steps": 8, "step_ms": 250, "message": key},
    )
    return store.enqueue(tenant, request)[0]


def test_killed_worker_job_is_recovered_by_another_worker(pg_urls, engines, tenants):
    store, (a, _) = JobStore(engines[0]), tenants
    job = long_job(store, a, "proc-kill-01")
    first = start_worker(pg_urls["app"], "--lease", "2", "--reap-every", "0.5")
    try:
        assert wait_for(lambda: store.get(a, job.job_id).progress > 0.2, 15)
    finally:
        first.send_signal(signal.SIGKILL)  # no cleanup: the lease is all that is left
        first.communicate(timeout=10)  # also closes the pipe
    assert store.get(a, job.job_id).status == JobStatus.RUNNING
    second = start_worker(pg_urls["app"], "--lease", "2", "--reap-every", "0.5")
    try:
        # lease expiry (<= 2 s) + retry backoff (2-2.5 s) + the job itself (~2 s)
        assert wait_for(lambda: store.get(a, job.job_id).status == JobStatus.SUCCEEDED, 30)
    finally:
        second.send_signal(signal.SIGTERM)
        second.communicate(timeout=15)
    view = store.get(a, job.job_id)
    assert view.attempt == 2 and view.result["echo"] == "proc-kill-01"
    kinds = [e.type.value for e in store.events(a, job.job_id)]
    assert kinds.count("STARTED") == 2 and "RETRY_SCHEDULED" in kinds
    assert kinds[-1] == "SUCCEEDED"


def test_sigterm_finishes_the_current_job_then_exits(pg_urls, engines, tenants):
    store, (a, _) = JobStore(engines[0]), tenants
    job = long_job(store, a, "proc-term-01")
    worker = start_worker(pg_urls["app"], "--lease", "5")
    assert wait_for(lambda: store.get(a, job.job_id).status == JobStatus.RUNNING, 15)
    worker.send_signal(signal.SIGTERM)
    output, _ = worker.communicate(timeout=30)
    assert worker.returncode == 0, output
    view = store.get(a, job.job_id)
    assert view.status == JobStatus.SUCCEEDED and view.attempt == 1
    assert '"event": "worker.stopping"' in output and '"event": "worker.stopped"' in output
    assert "postgresql" not in output  # the database URL (with its password) is never logged
