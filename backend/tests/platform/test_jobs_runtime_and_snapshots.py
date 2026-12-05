"""PLT-03 job runtime semantics and PLT-02 network/snapshot repositories, on real PostgreSQL
as the non-owner app role (forced RLS). Expected values are stated by hand, not produced by
the code under test."""

from __future__ import annotations

import json
import threading
import uuid
from pathlib import Path

import pytest
from sqlalchemy import text

from app.domain.v2.jobs import JobKind, JobQueue, JobRequest, JobStatus
from app.domain.v2.snapshot import WorldSnapshotV2
from app.jobs.store import IdempotencyConflict, JobFinished, JobStore, QuotaExceeded
from app.jobs.worker import WorkerConfig, run_one
from app.platform.db import make_engine, tenant_tx
from app.platform.errors import Conflict, LeaseLost, NotFound
from app.platform.network_store import InvalidRecord, NetworkStore, VersionMismatch
from app.platform.snapshot_store import CompileSettings, SnapshotStore

DEMO = Path(__file__).resolve().parents[2] / "app/data/snapshots/demo_mini.v2.json"
ENTITIES = ("sites", "lanes", "vehicles", "drivers", "legs", "shipments")


def smoke(key: str, max_attempts: int = 3, **payload) -> JobRequest:
    return JobRequest(
        kind=JobKind.SMOKE_ECHO, idempotency_key=key, payload=payload, max_attempts=max_attempts
    )


def ready_now(migrator) -> None:
    with migrator.begin() as c:
        c.execute(text("UPDATE jobs SET run_after = now()"))


def types(store, tenant, job_id) -> list[str]:
    return [e.type.value for e in store.events(tenant, job_id)]


# ------------------------------------------------------------------ idempotency


def test_replay_with_same_request_returns_the_same_job(engines, tenants):
    store, (a, _) = JobStore(engines[0]), tenants
    first, created = store.enqueue(a, smoke("idem-same-01", message="x"))
    again, created_again = store.enqueue(a, smoke("idem-same-01", message="x"))
    assert created and not created_again and again.job_id == first.job_id


@pytest.mark.parametrize(
    "other",
    [
        smoke("idem-diff-01", message="y"),  # different payload
        smoke("idem-diff-01", max_attempts=1, message="x"),  # different max_attempts
        JobRequest(kind=JobKind.SNAPSHOT_COMPILE, idempotency_key="idem-diff-01", payload={}),
    ],
    ids=["payload", "max_attempts", "kind"],
)
def test_same_key_with_a_different_request_is_a_conflict(engines, tenants, other):
    store, (a, _) = JobStore(engines[0]), tenants
    first, _ = store.enqueue(a, smoke("idem-diff-01", message="x"))
    with pytest.raises(IdempotencyConflict) as err:
        store.enqueue(a, other)
    assert err.value.status == 409 and err.value.details == {"job_id": str(first.job_id)}


def test_payload_key_order_does_not_matter(engines, tenants):
    store, (a, _) = JobStore(engines[0]), tenants
    first, _ = store.enqueue(a, smoke("idem-order-1", message="m", steps=1))
    again, created = store.enqueue(
        a,
        JobRequest(
            kind=JobKind.SMOKE_ECHO,
            idempotency_key="idem-order-1",
            payload={"steps": 1, "message": "m"},
        ),
    )  # jsonb equality, not text equality
    assert not created and again.job_id == first.job_id


def test_concurrent_duplicates_create_exactly_one_job(pg_urls, engines, tenants):
    a, _ = tenants
    engine = make_engine(pg_urls["app"], pool_size=10)
    store, results, errors = JobStore(engine), [], []
    barrier = threading.Barrier(10)

    def submit():
        barrier.wait()
        try:
            results.append(store.enqueue(a, smoke("idem-race-01", message="r")))
        except Exception as exc:  # pragma: no cover - reported below
            errors.append(exc)

    threads = [threading.Thread(target=submit) for _ in range(10)]
    [t.start() for t in threads]
    [t.join() for t in threads]
    engine.dispose()
    assert errors == []
    assert len({j.job_id for j, _ in results}) == 1
    assert sum(created for _, created in results) == 1
    with tenant_tx(engines[0], a) as c:
        assert c.execute(text("SELECT count(*) FROM jobs")).scalar_one() == 1
        assert c.execute(text("SELECT count(*) FROM job_events")).scalar_one() == 1


def test_active_job_quota_is_per_tenant(engines, tenants):
    store, (a, b) = JobStore(engines[0]), tenants
    store.enqueue(a, smoke("quota-0001"), max_active=2)
    store.enqueue(a, smoke("quota-0002"), max_active=2)
    with pytest.raises(QuotaExceeded):
        store.enqueue(a, smoke("quota-0003"), max_active=2)
    # a replay of an existing key is not a new job and is never refused by the quota
    assert not store.enqueue(a, smoke("quota-0001"), max_active=2)[1]
    assert store.enqueue(b, smoke("quota-0003"), max_active=2)[1]  # tenant B unaffected


# ------------------------------------------------------------------ cancellation


def test_cancel_matrix(engines, tenants):
    app, _ = engines
    store, (a, _) = JobStore(app), tenants
    queued, _ = store.enqueue(a, smoke("cx-queued-01"))
    first = store.request_cancel(a, queued.job_id)
    second = store.request_cancel(a, queued.job_id)  # repeatable, no new event
    assert first.status == second.status == JobStatus.CANCELLED
    assert types(store, a, queued.job_id) == ["QUEUED", "CANCELLED"]
    assert store.claim(JobQueue.CPU, "w1") is None  # a cancelled job never starts

    running, _ = store.enqueue(a, smoke("cx-running-1"))
    claim = store.claim(JobQueue.CPU, "w1")
    store.request_cancel(a, running.job_id)
    store.request_cancel(a, running.job_id)
    assert types(store, a, running.job_id) == ["QUEUED", "STARTED", "CANCEL_REQUESTED"]
    assert store.heartbeat(claim).cancel_requested
    store.cancelled(claim)
    assert store.get(a, running.job_id).status == JobStatus.CANCELLED

    done, _ = store.enqueue(a, smoke("cx-done-0001", steps=0))
    assert run_one(store, JobQueue.CPU, "w1")
    with pytest.raises(JobFinished):
        store.request_cancel(a, done.job_id)
    assert store.get(a, done.job_id).status == JobStatus.SUCCEEDED


def test_cancel_after_the_work_is_done_keeps_the_result(engines, tenants):
    store, (a, _) = JobStore(engines[0]), tenants
    job, _ = store.enqueue(a, smoke("cx-late-0001", steps=0))
    claim = store.claim(JobQueue.CPU, "w1")
    store.request_cancel(a, job.job_id)  # arrives while the worker is writing the result
    store.succeed(claim, {"ok": True})
    view = store.get(a, job.job_id)
    assert (
        view.status == JobStatus.SUCCEEDED and view.cancel_requested and view.result == {"ok": True}
    )


def test_running_job_stops_at_its_next_checkpoint(engines, tenants):
    store, (a, _) = JobStore(engines[0]), tenants
    job, _ = store.enqueue(a, smoke("cx-coop-0001", steps=50, step_ms=100))
    stopper = threading.Timer(0.6, lambda: store.request_cancel(a, job.job_id))
    stopper.start()
    assert run_one(store, JobQueue.CPU, "w1", WorkerConfig(lease_s=3))
    stopper.join()
    view = store.get(a, job.job_id)
    assert view.status == JobStatus.CANCELLED and view.progress < 0.5
    assert types(store, a, job.job_id)[-1] == "CANCELLED"


# ------------------------------------------------------------------ errors and retries


@pytest.mark.parametrize(("fail", "code"), [("permanent", "INJECTED"), ("crash", "HANDLER_ERROR")])
def test_permanent_faults_are_not_retried(engines, tenants, fail, code):
    store, (a, _) = JobStore(engines[0]), tenants
    job, _ = store.enqueue(a, smoke(f"perm-{fail}", steps=0, fail=fail))
    assert run_one(store, JobQueue.CPU, "w1")
    view = store.get(a, job.job_id)
    assert (view.status, view.attempt, view.error_code) == (JobStatus.FAILED, 1, code)
    with tenant_tx(engines[0], a) as c:
        assert c.execute(text("SELECT topic FROM outbox")).scalars().all() == ["job.completed"]


def test_retryable_fault_is_retried_with_backoff_then_succeeds_never(engines, tenants):
    app, migrator = engines
    store, (a, _) = JobStore(app), tenants
    job, _ = store.enqueue(a, smoke("retry-00001", max_attempts=3, steps=0, fail="retryable"))
    assert run_one(store, JobQueue.CPU, "w1")
    view = store.get(a, job.job_id)
    assert view.status == JobStatus.QUEUED and view.error_code == "TRANSIENT"
    with tenant_tx(app, a) as c:
        wait = c.execute(
            text("SELECT extract(epoch FROM run_after - now()) FROM jobs")
        ).scalar_one()
    assert 1.0 < float(wait) <= 2.5  # 2^1 s plus at most 25 % jitter
    assert not run_one(store, JobQueue.CPU, "w1")  # not before its backoff
    for _ in range(2):
        ready_now(migrator)
        assert run_one(store, JobQueue.CPU, "w1")
    view = store.get(a, job.job_id)
    assert view.status == JobStatus.FAILED and view.attempt == 3
    assert types(store, a, job.job_id).count("RETRY_SCHEDULED") == 2


def test_invalid_payload_fails_without_running(engines, tenants):
    store, (a, _) = JobStore(engines[0]), tenants
    job, _ = store.enqueue(a, smoke("bad-payload1", steps="many"))
    assert run_one(store, JobQueue.CPU, "w1")
    view = store.get(a, job.job_id)
    assert view.status == JobStatus.FAILED and view.error_code == "INVALID_PAYLOAD"


def test_handler_time_limit(engines, tenants, monkeypatch):
    from dataclasses import replace

    from app.jobs import handlers

    spec = handlers.REGISTRY[JobKind.SMOKE_ECHO]
    monkeypatch.setitem(handlers.REGISTRY, JobKind.SMOKE_ECHO, replace(spec, timeout_s=0.3))
    store, (a, _) = JobStore(engines[0]), tenants
    job, _ = store.enqueue(a, smoke("timeout-0001", steps=1, step_ms=5000))
    assert run_one(store, JobQueue.CPU, "w1")
    view = store.get(a, job.job_id)
    assert (view.status, view.error_code) == (JobStatus.FAILED, "TIMEOUT")


def test_heartbeat_keeps_a_long_job_alive_past_its_initial_lease(pg_urls, engines, tenants):
    store, (a, _) = JobStore(engines[0]), tenants
    job, _ = store.enqueue(a, smoke("long-lease-1", steps=3, step_ms=900))
    stop = threading.Event()

    def reaper():  # another worker's reaper runs the whole time
        reaper_store = JobStore(make_engine(pg_urls["app"], pool_size=1))
        while not stop.wait(0.2):
            reaper_store.requeue_expired()
        reaper_store.engine.dispose()

    t = threading.Thread(target=reaper)
    t.start()
    try:
        assert run_one(store, JobQueue.CPU, "w1", WorkerConfig(lease_s=1))  # job takes ~2.7 s
    finally:
        stop.set()
        t.join()
    view = store.get(a, job.job_id)
    assert view.status == JobStatus.SUCCEEDED and view.attempt == 1


def test_stale_worker_cannot_write_progress_or_overwrite_a_terminal_state(engines, tenants):
    app, migrator = engines
    store, (a, _) = JobStore(app), tenants
    job, _ = store.enqueue(a, smoke("stale-00001"))
    old = store.claim(JobQueue.CPU, "w-old")
    with migrator.begin() as c:
        c.execute(text("UPDATE jobs SET lease_expires_at = now() - interval '1 s'"))
    store.requeue_expired()
    ready_now(migrator)
    new = store.claim(JobQueue.CPU, "w-new")
    store.succeed(new, {"by": "new"})
    for write in (
        lambda: store.progress(old, 0.5),
        lambda: store.heartbeat(old),
        lambda: store.fail(old, "X", "x", retryable=True),
        lambda: store.cancelled(old),
        lambda: store.succeed(old, {"by": "old"}),
    ):
        with pytest.raises(LeaseLost):
            write()
    view = store.get(a, job.job_id)
    assert view.status == JobStatus.SUCCEEDED and view.result == {"by": "new"}


def test_expired_lease_with_no_attempt_left_fails_and_emits_outbox(engines, tenants):
    app, migrator = engines
    store, (a, _) = JobStore(app), tenants
    job, _ = store.enqueue(a, smoke("lease-last-1", max_attempts=1))
    store.claim(JobQueue.CPU, "w-dead")
    with migrator.begin() as c:
        c.execute(text("UPDATE jobs SET lease_expires_at = now() - interval '1 s'"))
    assert store.requeue_expired() == 1
    view = store.get(a, job.job_id)
    assert (view.status, view.error_code) == (JobStatus.FAILED, "LEASE_EXPIRED")
    with tenant_tx(app, a) as c:
        assert c.execute(text("SELECT count(*) FROM outbox")).scalar_one() == 1


def test_events_have_contiguous_sequence_numbers(engines, tenants):
    store, (a, _) = JobStore(engines[0]), tenants
    job, _ = store.enqueue(a, smoke("seq-00000001", steps=5))
    run_one(store, JobQueue.CPU, "w1")
    seqs = [e.seq for e in store.events(a, job.job_id)]
    assert seqs == list(range(1, len(seqs) + 1)) == list(range(1, 9))
    assert store.get(a, job.job_id).last_event_seq == 8


# ------------------------------------------------------------------ fairness


def test_per_tenant_running_cap_lets_other_tenants_through(engines, tenants):
    store, (a, b) = JobStore(engines[0]), tenants
    for i in range(3):
        store.enqueue(a, smoke(f"fair-a-{i:04d}"))
    store.enqueue(b, smoke("fair-b-0000"))
    first = store.claim(JobQueue.CPU, "w1", tenant_cap=1)
    second = store.claim(JobQueue.CPU, "w2", tenant_cap=1)
    third = store.claim(JobQueue.CPU, "w3", tenant_cap=1)
    assert first.tenant_id == a and second.tenant_id == b and third is None


def test_concurrent_claims_never_hand_out_a_job_twice(pg_urls, engines, tenants):
    a, _ = tenants
    store = JobStore(engines[0])
    for i in range(20):
        store.enqueue(a, smoke(f"claim-{i:04d}"))
    engine = make_engine(pg_urls["app"], pool_size=8)
    shared, claimed, lock = JobStore(engine), [], threading.Lock()

    def worker(n):
        while (c := shared.claim(JobQueue.CPU, f"w{n}", tenant_cap=100)) is not None:
            with lock:
                claimed.append(c.job_id)

    threads = [threading.Thread(target=worker, args=(n,)) for n in range(8)]
    [t.start() for t in threads]
    [t.join() for t in threads]
    engine.dispose()
    assert len(claimed) == 20 and len(set(claimed)) == 20


def test_job_stats_have_no_tenant_labels(engines, tenants):
    store, (a, b) = JobStore(engines[0]), tenants
    store.enqueue(a, smoke("stats-a-0001"))
    store.enqueue(b, smoke("stats-b-0001"))
    assert [(q, s, n) for q, s, n, _ in store.stats()] == [("cpu", "queued", 2)]


# ------------------------------------------------------------------ network records (PLT-02)


def seed(network: NetworkStore, tenant) -> dict:
    doc = json.loads(DEMO.read_text())
    for entity in ENTITIES:
        for item in doc[entity]:
            rid = item.get("id") or f"{item['origin']}-{item['destination']}"
            network.create(tenant, entity, rid, item, source="seed")
    return doc


def settings_of(doc: dict) -> CompileSettings:
    return CompileSettings.model_validate(
        {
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
    )


def test_network_records_crud_with_optimistic_concurrency(engines, tenants):
    network, (a, _) = NetworkStore(engines[0]), tenants
    doc = json.loads(DEMO.read_text())
    site = doc["sites"][0]
    created = network.create(a, "sites", site["id"], site)
    assert created.version == 1 and created.data["id"] == site["id"]
    with pytest.raises(Conflict):
        network.create(a, "sites", site["id"], site)
    changed = network.replace(
        a, "sites", site["id"], {**site, "name": "Renamed"}, expected_version=1
    )
    assert changed.version == 2 and changed.data["name"] == "Renamed"
    with pytest.raises(VersionMismatch) as stale:
        network.replace(a, "sites", site["id"], site, expected_version=1)
    assert stale.value.details == {"current_version": 2}
    with pytest.raises(VersionMismatch):
        network.delete(a, "sites", site["id"], expected_version=1)
    network.delete(a, "sites", site["id"], expected_version=2)
    assert network.get(a, "sites", site["id"]) is None
    with pytest.raises(NotFound):
        network.delete(a, "sites", site["id"], expected_version=2)


def test_network_records_are_validated_on_write(engines, tenants):
    network, (a, _) = NetworkStore(engines[0]), tenants
    with pytest.raises(InvalidRecord):
        network.create(a, "sites", "S1", {"id": "S1"})  # missing required fields
    with pytest.raises(InvalidRecord):
        network.create(a, "spaceships", "X1", {})
    site = json.loads(DEMO.read_text())["sites"][0]
    with pytest.raises(InvalidRecord):
        network.create(a, "sites", "OTHER", site)  # data.id must equal the record id


def test_network_records_are_isolated_between_tenants(engines, tenants):
    app, _ = engines
    network, (a, b) = NetworkStore(app), tenants
    site = json.loads(DEMO.read_text())["sites"][0]
    network.create(a, "sites", site["id"], site)
    assert network.get(b, "sites", site["id"]) is None
    assert network.list(b, "sites") == []
    with pytest.raises(NotFound):
        network.replace(b, "sites", site["id"], site, expected_version=1)
    with pytest.raises(NotFound):
        network.delete(b, "sites", site["id"], expected_version=1)
    network.create(b, "sites", site["id"], site)  # same id in tenant B is independent
    assert network.get(a, "sites", site["id"]).version == 1
    # a forged tenant_id is refused by WITH CHECK
    with tenant_tx(app, a) as c, pytest.raises(Exception, match="row-level security"):
        c.execute(
            text(
                "INSERT INTO network_records (tenant_id, entity, record_id, data)"
                " VALUES (:t, 'sites', 'FORGED', '{}')"
            ),
            {"t": b},
        )


# ------------------------------------------------------------------ snapshot compile (PLT-02)


def test_compile_job_stores_a_valid_snapshot_once(engines, tenants):
    app, _ = engines
    jobs, network, snaps, (a, b) = JobStore(app), NetworkStore(app), SnapshotStore(app), tenants
    doc = seed(network, a)
    payload = {"settings": settings_of(doc).model_dump(mode="json")}
    job, _ = jobs.enqueue(
        a,
        JobRequest(kind=JobKind.SNAPSHOT_COMPILE, idempotency_key="compile-0001", payload=payload),
    )
    assert run_one(jobs, JobQueue.CPU, "w1")
    result = jobs.get(a, job.job_id).result
    assert result["schema"] == "snapshot.compile/1" and result["valid"] and result["created"]
    stored = snaps.get(a, uuid.UUID(result["snapshot_uuid"]))
    assert isinstance(stored, WorldSnapshotV2)
    for entity in ENTITIES:  # every record made it, unchanged
        assert len(getattr(stored, entity)) == len(doc[entity])
    assert stored.tenant_id == a and stored.watermarks[0].record_count == sum(
        len(doc[e]) for e in ENTITIES
    )
    # compiling the unchanged network again deduplicates (same content hash)
    again, _ = jobs.enqueue(
        a,
        JobRequest(kind=JobKind.SNAPSHOT_COMPILE, idempotency_key="compile-0002", payload=payload),
    )
    run_one(jobs, JobQueue.CPU, "w1")
    second = jobs.get(a, again.job_id).result
    assert second["content_hash"] == result["content_hash"] and not second["created"]
    page, cursor = snaps.list(a)
    assert len(page) == 1 and cursor is None
    assert snaps.list(b) == ([], None) and snaps.get(b, page[0].snapshot_uuid) is None
    assert snaps.load_by_hash(b, result["content_hash"]) is None
    with tenant_tx(app, a) as c:
        topics = c.execute(text("SELECT topic FROM outbox ORDER BY id")).scalars().all()
    assert topics == ["snapshot.created", "job.completed", "job.completed"]


def test_compile_of_an_invalid_network_reports_and_stores_nothing(engines, tenants):
    app, _ = engines
    network, snaps, (a, _) = NetworkStore(app), SnapshotStore(app), tenants
    doc = seed(network, a)
    leg = doc["legs"][0]
    network.replace(
        a, "legs", leg["id"], {**leg, "vehicle_id": "NO-SUCH-VEHICLE"}, expected_version=1
    )
    outcome = snaps.compile(a, settings_of(doc))
    assert not outcome.report.valid and outcome.snapshot is None
    assert outcome.report.errors >= 1
    assert snaps.list(a) == ([], None)


def test_activation_keeps_one_active_snapshot(engines, tenants):
    app, _ = engines
    network, snaps, (a, b) = NetworkStore(app), SnapshotStore(app), tenants
    doc = seed(network, a)
    first = snaps.compile(a, settings_of(doc)).snapshot
    site = doc["sites"][0]
    network.replace(a, "sites", site["id"], {**site, "name": "Changed"}, expected_version=1)
    second = snaps.compile(a, settings_of(doc)).snapshot
    assert first.content_hash != second.content_hash
    snaps.activate(a, first.snapshot_uuid)
    snaps.activate(a, second.snapshot_uuid)
    snaps.activate(a, second.snapshot_uuid)  # no-op
    assert snaps.active(a).snapshot_uuid == second.snapshot_uuid
    with pytest.raises(NotFound):
        snaps.activate(b, second.snapshot_uuid)
    assert snaps.active(b) is None
    page, cursor = snaps.list(a, limit=1)
    assert page[0].snapshot_uuid == second.snapshot_uuid and cursor
    rest, end = snaps.list(a, cursor=cursor, limit=1)
    assert rest[0].snapshot_uuid == first.snapshot_uuid and end is None


def test_snapshot_job_cannot_load_another_tenants_snapshot(engines, tenants):
    app, _ = engines
    jobs, network, snaps, (a, b) = JobStore(app), NetworkStore(app), SnapshotStore(app), tenants
    digest = snaps.compile(a, settings_of(seed(network, a))).snapshot.content_hash
    own, _ = jobs.enqueue(a, smoke("load-own-001", steps=0, snapshot_hash=digest))
    foreign, _ = jobs.enqueue(b, smoke("load-for-001", steps=0, snapshot_hash=digest))
    run_one(jobs, JobQueue.CPU, "w1")
    run_one(jobs, JobQueue.CPU, "w1")
    assert jobs.get(a, own.job_id).status == JobStatus.SUCCEEDED
    view = jobs.get(b, foreign.job_id)
    assert (view.status, view.error_code) == (JobStatus.FAILED, "SNAPSHOT_NOT_FOUND")


def test_recompile_from_latest_bumps_revision_only_when_content_changed(engines, tenants):
    app, _ = engines
    network, snaps, (a, b) = NetworkStore(app), SnapshotStore(app), tenants
    from app.platform.snapshot_store import NoBaseline

    with pytest.raises(NoBaseline):
        snaps.compile(b)  # no baseline yet: the first snapshot needs explicit settings
    doc = seed(network, a)
    first = snaps.compile(a, settings_of(doc)).snapshot
    same = snaps.compile(a)  # nothing changed: deduplicated, same revision
    assert not same.created and same.snapshot.snapshot_uuid == first.snapshot_uuid
    site = doc["sites"][0]
    network.replace(a, "sites", site["id"], {**site, "name": "Changed"}, expected_version=1)
    bumped = snaps.compile(a)
    assert bumped.created and bumped.snapshot.revision == first.revision + 1
    assert bumped.snapshot.snapshot_id == first.snapshot_id
