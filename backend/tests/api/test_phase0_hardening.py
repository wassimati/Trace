"""Phase 0 regressions: interrupted runs, atomic admission, session limits/GC, durable quota."""

from __future__ import annotations

import sqlite3
import threading
from datetime import UTC, datetime, timedelta

import pytest
from fastapi.testclient import TestClient

from app.agents.llm_port import ProviderUnavailable
from app.api.schemas import RunStatus, RunView
from app.api.service import TraceService
from app.config import Settings, get_settings
from app.main import create_app
from app.persistence.db import Database
from app.persistence.quota import PersistentDailyLimit
from app.persistence.repository import AdmissionRefused, Repository, RunLimits

TEXT = "T-07 failed its pre-departure refrigeration check at 08:20. Repair needs about 90 minutes."


def settings_for(tmp_path, **kw) -> Settings:
    return Settings(_env_file=None, trace_env="test", trace_db_path=str(tmp_path / "t.db"), **kw)


def view(session_id: str, n: int) -> RunView:
    stamp = datetime.now(UTC)
    return RunView(
        run_id=f"run-{n:04d}",
        session_id=session_id,
        world_id="demo-mini",
        world_version=1,
        status=RunStatus.INTAKE,
        mode="DETERMINISTIC",
        created_at=stamp,
        updated_at=stamp,
    )


def seed_orphans(path, count: int, *, instance: str, heartbeat: datetime) -> list[str]:
    repo = Repository(Database(path))
    sessions = [repo.create_session(1) for _ in range(count)]
    for i, sid in enumerate(sessions):
        repo.admit_run(view(sid, i), None, RunLimits(1, 1000), instance)
    repo.db.execute("UPDATE runs SET heartbeat_at = ?", (heartbeat.isoformat(),))
    repo.db.close()
    return sessions


def test_more_than_eight_orphaned_runs_never_block_a_restarted_service(tmp_path):
    s = settings_for(tmp_path)
    sessions = seed_orphans(s.db_path, 9, instance="dead-process", heartbeat=datetime.now(UTC))
    service = TraceService(s)  # restart
    assert service.interrupted_at_start == 9
    assert service.repo.active_runs() == 0
    run = service.repo.get_run(sessions[0], "run-0000")
    assert run.status == RunStatus.FAILED and "interrupted" in run.error.lower()
    events = service.repo.events(sessions[0], "run-0000")
    assert events[-1].type.value == "RUN_FAILED" and events[-1].seq == run.last_event_seq


def test_multi_instance_mode_keeps_live_runs_and_fails_only_expired_heartbeats(tmp_path):
    s = settings_for(tmp_path, trace_single_instance=False, trace_run_stale_after_s=60)
    seed_orphans(s.db_path, 2, instance="other-live-process", heartbeat=datetime.now(UTC))
    service = TraceService(s)
    assert service.interrupted_at_start == 0 and service.repo.active_runs() == 2
    service.repo.db.execute(
        "UPDATE runs SET heartbeat_at = ?",
        ((datetime.now(UTC) - timedelta(minutes=5)).isoformat(),),
    )
    assert service.reconcile() == 2 and service.repo.active_runs() == 0


def test_admission_is_atomic_under_concurrency(tmp_path):
    repo = Repository(Database(tmp_path / "t.db"))
    sid = repo.create_session(1)
    results: list[str] = []
    barrier = threading.Barrier(12)

    def attempt(n: int) -> None:
        barrier.wait()
        try:
            repo.admit_run(view(sid, n), None, RunLimits(1, 8), "me")
            results.append("ok")
        except AdmissionRefused:
            results.append("refused")

    threads = [threading.Thread(target=attempt, args=(n,)) for n in range(12)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert results.count("ok") == 1 and repo.active_runs(sid) == 1


def test_global_limit_counts_with_sql_and_idempotency_returns_same_run(tmp_path):
    repo = Repository(Database(tmp_path / "t.db"))
    sids = [repo.create_session(1) for _ in range(3)]
    repo.admit_run(view(sids[0], 1), "k", RunLimits(1, 2), "me")
    again = repo.admit_run(view(sids[0], 99), "k", RunLimits(1, 2), "me")
    assert again.run_id == "run-0001"
    repo.admit_run(view(sids[1], 2), None, RunLimits(1, 2), "me")
    with pytest.raises(AdmissionRefused) as refused:
        repo.admit_run(view(sids[2], 3), None, RunLimits(1, 2), "me")
    assert refused.value.scope == "global"


def test_existing_database_is_upgraded_in_place(tmp_path):
    path = tmp_path / "old.db"
    conn = sqlite3.connect(path)
    conn.executescript(
        "CREATE TABLE sessions (id TEXT PRIMARY KEY, created_at TEXT NOT NULL,"
        " world_version INTEGER NOT NULL);"
        "CREATE TABLE runs (id TEXT PRIMARY KEY, session_id TEXT NOT NULL, idempotency_key TEXT,"
        " view TEXT NOT NULL, created_at TEXT NOT NULL);"
    )
    conn.execute("INSERT INTO sessions VALUES ('s1', '2026-12-01T00:00:00+00:00', 1)")
    conn.execute(
        "INSERT INTO runs VALUES ('run-0001', 's1', NULL, ?, '2026-12-01T00:00:00+00:00')",
        (view("s1", 1).model_copy(update={"status": RunStatus.COMPLETED}).model_dump_json(),),
    )
    conn.commit()
    conn.close()
    repo = Repository(Database(path))
    assert repo.db.execute("SELECT status FROM runs")[0][0] == "COMPLETED"
    assert repo.active_runs() == 0


def test_session_creation_is_rate_limited_per_client(tmp_path):
    app = create_app()
    s = settings_for(tmp_path, trace_session_create_per_minute=3)
    app.dependency_overrides[get_settings] = lambda: s
    with TestClient(app) as c:
        codes = [c.post("/api/sessions").status_code for _ in range(4)]
    assert codes == [201, 201, 201, 429]


def test_idle_sessions_are_collected_with_their_runs_but_active_ones_are_kept(tmp_path):
    s = settings_for(tmp_path, trace_session_ttl_hours=1)
    service = TraceService(s)
    idle, busy, fresh = (service.repo.create_session(1) for _ in range(3))
    service.repo.admit_run(view(idle, 1), None, RunLimits(1, 8), service.instance_id)
    service.repo.db.execute("UPDATE runs SET status = 'COMPLETED' WHERE id = 'run-0001'")
    service.repo.admit_run(view(busy, 2), None, RunLimits(1, 8), service.instance_id)
    old = (datetime.now(UTC) - timedelta(hours=3)).isoformat()
    service.repo.db.execute(
        "UPDATE sessions SET last_seen = ? WHERE id IN (?, ?)", (old, idle, busy)
    )
    assert service.collect_garbage(force=True) == 1
    assert not service.repo.session_exists(idle)
    assert service.repo.db.execute("SELECT COUNT(*) FROM runs WHERE id = 'run-0001'")[0][0] == 0
    assert service.repo.session_exists(busy) and service.repo.session_exists(fresh)


def test_daily_llm_budget_survives_restart_and_is_atomic(tmp_path):
    path = tmp_path / "t.db"
    first = PersistentDailyLimit(2, Database(path))
    first.take()
    first.take()
    restarted = PersistentDailyLimit(2, Database(path))
    with pytest.raises(ProviderUnavailable):
        restarted.take()
    shared = PersistentDailyLimit(5, Database(tmp_path / "c.db"))
    taken: list[bool] = []

    def take() -> None:
        try:
            shared.take()
            taken.append(True)
        except ProviderUnavailable:
            taken.append(False)

    threads = [threading.Thread(target=take) for _ in range(20)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert taken.count(True) == 5 and shared.used_today == 5


def test_demo_run_still_completes_end_to_end(client):
    sid = client.post("/api/sessions").json()["session_id"]
    h = {"X-Trace-Session": sid}
    run_id = client.post("/api/runs", headers=h, json={"incident_text": TEXT}).json()["run_id"]
    for _ in range(400):
        v = client.get(f"/api/runs/{run_id}", headers=h).json()
        if v["status"] in {"COMPLETED", "FAILED"}:
            break
        threading.Event().wait(0.05)
    assert v["status"] == "COMPLETED", v.get("error")
