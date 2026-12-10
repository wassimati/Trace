"""PLT-04 outbox relay and idempotent consumers, on real PostgreSQL as the non-owner app role
(forced RLS). Expected values are stated by hand, not produced by the code under test."""

from __future__ import annotations

import threading
import time
import uuid
from datetime import timedelta

import pytest
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError

from app.domain.v2.jobs import JobKind, JobQueue, JobRequest
from app.jobs.outbox import (
    AUDIT_CONSUMER,
    CONSUMERS,
    Consumer,
    ConsumerError,
    OutboxRelay,
    RelayConfig,
    consume,
    outbox_stats,
)
from app.jobs.store import JobStore, backoff_seconds
from app.jobs.worker import RelayStep, run_one
from app.platform.audit import append_audit, verify_chain
from app.platform.db import make_engine, system_tx, tenant_tx


class Recorder:
    """A test consumer: its effect is one audit entry `test.<name>` per event."""

    def __init__(self, name: str, topics=("job.completed",), fail: Exception | None = None):
        self.name, self.fail = name, fail
        self.calls: list[tuple[uuid.UUID, str, int]] = []
        self._lock = threading.Lock()
        self.consumer = Consumer(name, topics, self.handle)

    def handle(self, conn, event) -> None:
        tenant = conn.execute(text("SELECT current_setting('app.tenant_id', true)")).scalar_one()
        visible = conn.execute(text("SELECT count(*) FROM outbox")).scalar_one()
        with self._lock:
            self.calls.append((event.event_id, tenant, visible))
        if self.fail is not None:
            raise self.fail
        append_audit(
            conn,
            event.tenant_id,
            actor="test",
            action=f"test.{self.name}",
            subject=str(event.event_id),
            at=event.occurred_at,
            data={},
        )


def emit(app, tenant, topic="job.completed", **payload) -> uuid.UUID:
    """A producer: one outbox row in its own tenant transaction; returns the event id."""
    from app.platform.audit import canonical

    with tenant_tx(app, tenant) as c:
        return c.execute(
            text(
                "INSERT INTO outbox (tenant_id, topic, payload) VALUES (:t, :tp, CAST(:p AS jsonb))"
                " RETURNING event_id"
            ),
            {"t": tenant, "tp": topic, "p": canonical(payload or {"job_id": str(uuid.uuid4())})},
        ).scalar_one()


def effects(migrator, action: str, event_id=None) -> int:
    with migrator.begin() as c:
        return c.execute(
            text(
                "SELECT count(*) FROM audit_log WHERE action = :a"
                " AND (CAST(:s AS text) IS NULL OR subject = :s)"
            ),
            {"a": action, "s": None if event_id is None else str(event_id)},
        ).scalar_one()


def row(migrator, event_id):
    with migrator.begin() as c:
        return c.execute(
            text(
                "SELECT attempts, published_at, failed_at, last_error, next_attempt_at,"
                " lease_owner, claim_token, now() AS db_now FROM outbox WHERE event_id = :e"
            ),
            {"e": event_id},
        ).one()


def make_due(migrator) -> None:
    with migrator.begin() as c:
        c.execute(text("UPDATE outbox SET next_attempt_at = now() WHERE published_at IS NULL"))


def expire_leases(migrator) -> None:
    with migrator.begin() as c:
        c.execute(
            text(
                "UPDATE outbox SET lease_expires_at = now() - interval '1 s'"
                " WHERE lease_expires_at IS NOT NULL"
            )
        )


# ------------------------------------------------------------------ happy path


def test_job_completion_is_relayed_once_to_the_built_in_audit_consumer(engines, tenants):
    app, _ = engines
    a, _ = tenants
    store = JobStore(app)
    job, _ = store.enqueue(
        a, JobRequest(kind=JobKind.SMOKE_ECHO, idempotency_key="relay-0001", payload={})
    )
    assert run_one(store, JobQueue.CPU, "w1")
    assert "audit.fan-out" in CONSUMERS and CONSUMERS["audit.fan-out"] is AUDIT_CONSUMER
    relay = OutboxRelay(app, "relay-1")  # the process registry
    run = relay.run_once()
    assert (run.claimed, run.published) == (1, 1)
    with tenant_tx(app, a) as c:
        entries = c.execute(
            text("SELECT actor, subject, data FROM audit_log WHERE action = 'event.job.completed'")
        ).all()
        assert verify_chain(c, a) is None
        published = c.execute(text("SELECT published_at FROM outbox")).scalar_one()
        consumed = c.execute(text("SELECT consumer FROM outbox_consumed")).scalars().all()
    assert len(entries) == 1
    assert entries[0].actor == "system:outbox" and entries[0].subject == f"job:{job.job_id}"
    assert entries[0].data["status"] == "succeeded" and entries[0].data["kind"] == "smoke.echo"
    assert published is not None and consumed == ["audit.fan-out"]
    assert relay.run_once().claimed == 0  # nothing left


def test_snapshot_event_is_fanned_out_to_audit_and_decision_events_are_not(engines, tenants):
    app, _ = engines
    a, _ = tenants
    snap = uuid.uuid4()
    emit(
        app, a, "snapshot.created", snapshot_uuid=str(snap), content_hash="sha256:x", activated=True
    )
    emit(app, a, "decision.approved", event_id=str(uuid.uuid4()), decision_id="d-1")
    assert OutboxRelay(app, "r").run_once().published == 2
    with tenant_tx(app, a) as c:
        entries = c.execute(text("SELECT action, subject, data FROM audit_log")).all()
    assert [(e.action, e.subject) for e in entries] == [
        ("event.snapshot.created", f"snapshot:{snap}")
    ]
    assert entries[0].data["activated"] is True and entries[0].data["content_hash"] == "sha256:x"


def test_event_id_comes_from_the_payload_or_is_generated(engines, tenants):
    app, _ = engines
    a, _ = tenants
    given = uuid.uuid4()
    assert emit(app, a, "decision.approved", event_id=str(given), decision_id="d") == given
    one, two = emit(app, a), emit(app, a)
    assert one != two and isinstance(one, uuid.UUID)


def test_topic_without_consumer_is_published(engines, tenants):
    app, migrator = engines
    a, _ = tenants
    eid = emit(app, a, "plan.invalidated", plan_id="p")
    run = OutboxRelay(app, "r", consumers=[]).run_once()
    assert run.outcomes == {eid: "published"} and row(migrator, eid).published_at is not None


# ------------------------------------------------------------------ idempotent consumers


def test_duplicate_delivery_applies_the_consumer_effect_once(engines, tenants):
    app, migrator = engines
    a, _ = tenants
    rec = Recorder("dup")
    relay = OutboxRelay(app, "r", consumers=[rec.consumer])
    eid = emit(app, a)
    assert relay.run_once().published == 1
    # the same event delivered again (at-least-once: e.g. a relay that published but whose
    # mark was lost): make it pending again, as an operator re-drive would
    with migrator.begin() as c:
        c.execute(text("UPDATE outbox SET published_at = NULL, next_attempt_at = now()"))
    assert relay.run_once().published == 1
    assert len(rec.calls) == 1  # the dedupe row stopped the second handle call
    assert effects(migrator, "test.dup", eid) == 1
    # direct duplicate in one transaction
    with migrator.begin() as c:
        c.execute(text("UPDATE outbox SET published_at = NULL, next_attempt_at = now()"))
    [event] = relay.claim()
    with tenant_tx(app, a) as c:
        assert consume(c, rec.consumer, event) is False
    assert effects(migrator, "test.dup", eid) == 1


def test_failed_consumer_does_not_rerun_its_successful_sibling(engines, tenants):
    app, migrator = engines
    a, _ = tenants
    ok, bad = Recorder("ok"), Recorder("bad", fail=RuntimeError("boom"))
    eid = emit(app, a)
    relay = OutboxRelay(app, "r", consumers=[ok.consumer, bad.consumer], backoff=lambda _: 0)
    assert relay.run_once().outcomes == {eid: "retry:bad:CONSUMER_ERROR"}
    assert effects(migrator, "test.ok", eid) == 1 and effects(migrator, "test.bad", eid) == 0
    bad.fail = None  # the fault is fixed
    assert relay.run_once().outcomes == {eid: "published"}
    assert len(ok.calls) == 1 and len(bad.calls) == 2
    assert effects(migrator, "test.ok", eid) == 1 and effects(migrator, "test.bad", eid) == 1


# ------------------------------------------------------------------ leases and fencing


def test_relay_dies_mid_delivery_and_the_event_is_redelivered_once(engines, tenants):
    app, migrator = engines
    a, _ = tenants
    rec = Recorder("crash")
    eid = emit(app, a)
    dead = OutboxRelay(app, "dead", consumers=[rec.consumer])
    [claimed] = dead.claim()  # ... and the process dies before delivering
    other = OutboxRelay(app, "other", consumers=[rec.consumer])
    assert other.run_once().claimed == 0  # leased: not delivered twice at the same time
    expire_leases(migrator)
    run = other.run_once()
    assert run.outcomes == {eid: "published"}
    r = row(migrator, eid)
    assert r.attempts == 2 and r.claim_token == 2 and r.lease_owner is None
    assert dead.deliver(claimed) == "lease_lost"  # the old owner comes back: nothing written
    assert len(rec.calls) == 1 and effects(migrator, "test.crash", eid) == 1


def test_stale_owner_cannot_mark_published(engines, tenants):
    app, migrator = engines
    a, _ = tenants
    rec = Recorder("stale")
    eid = emit(app, a)
    old = OutboxRelay(app, "old", consumers=[rec.consumer])
    new = OutboxRelay(app, "new", consumers=[rec.consumer])
    [stale] = old.claim()
    expire_leases(migrator)
    [fresh] = new.claim()
    assert fresh.claim_token == stale.claim_token + 1
    assert old.deliver(stale) == "lease_lost"
    r = row(migrator, eid)
    assert r.published_at is None and r.lease_owner == "new" and rec.calls == []
    assert effects(migrator, "test.stale") == 0
    assert new.deliver(fresh) == "published"
    assert effects(migrator, "test.stale", eid) == 1


def test_last_attempt_lost_by_a_dead_relay_goes_to_the_dead_letter(engines, tenants):
    app, migrator = engines
    a, _ = tenants
    eid = emit(app, a)
    relay = OutboxRelay(app, "r", RelayConfig(max_attempts=1), consumers=[])
    assert len(relay.claim()) == 1  # the only attempt, then the relay dies
    expire_leases(migrator)
    assert relay.claim() == []
    r = row(migrator, eid)
    assert r.failed_at is not None and r.last_error == "relay:LEASE_EXPIRED"
    assert r.published_at is None and r.attempts == 1


# ------------------------------------------------------------------ retry, dead letter


def test_failure_retries_with_backoff_then_dead_letters(engines, tenants):
    app, migrator = engines
    a, _ = tenants
    rec = Recorder("flaky", fail=RuntimeError("password=hunter2 secret"))
    eid = emit(app, a)
    relay = OutboxRelay(
        app, "r", RelayConfig(max_attempts=3), consumers=[rec.consumer], backoff=lambda n: 60.0 * n
    )
    assert relay.run_once().outcomes == {eid: "retry:flaky:CONSUMER_ERROR"}
    r = row(migrator, eid)
    assert r.attempts == 1 and r.lease_owner is None and r.failed_at is None
    assert timedelta(seconds=55) < r.next_attempt_at - r.db_now <= timedelta(seconds=60)
    assert relay.run_once().claimed == 0  # not due yet: backoff is respected
    make_due(migrator)
    assert relay.run_once().outcomes == {eid: "retry:flaky:CONSUMER_ERROR"}
    r = row(migrator, eid)
    assert timedelta(seconds=115) < r.next_attempt_at - r.db_now <= timedelta(seconds=120)
    make_due(migrator)
    assert relay.run_once().outcomes == {eid: "dead:flaky:CONSUMER_ERROR"}
    r = row(migrator, eid)
    assert r.attempts == 3 and r.failed_at is not None and r.published_at is None
    assert r.last_error == "flaky:CONSUMER_ERROR"  # a code, never the exception text
    with migrator.begin() as c:
        dumped = c.execute(text("SELECT row_to_json(o)::text FROM outbox o")).scalar_one()
    assert "hunter2" not in dumped and "secret" not in dumped
    make_due(migrator)
    assert relay.run_once().claimed == 0  # the dead letter is never claimed again
    assert len(rec.calls) == 3 and effects(migrator, "test.flaky") == 0
    stats = {s: n for s, n, _ in outbox_stats(app)}
    assert stats == {"failed": 1}


def test_non_retryable_consumer_error_dead_letters_at_once(engines, tenants):
    app, migrator = engines
    a, _ = tenants
    rec = Recorder("strict", fail=ConsumerError("INVALID_EVENT", retryable=False))
    eid = emit(app, a)
    relay = OutboxRelay(app, "r", consumers=[rec.consumer])
    assert relay.run_once().outcomes == {eid: "dead:strict:INVALID_EVENT"}
    assert row(migrator, eid).attempts == 1


def test_default_backoff_is_exponential_jittered_and_capped():
    import random

    rng = random.Random(7)
    for attempt, base in ((1, 2.0), (2, 4.0), (3, 8.0), (7, 128.0)):
        for _ in range(50):
            assert base <= backoff_seconds(attempt, rng) <= base * 1.25
    assert backoff_seconds(12, rng) == 300.0  # 4096 s capped at 5 minutes


@pytest.mark.parametrize(
    "kwargs", [{"lease_s": 0}, {"batch": 0}, {"max_attempts": 0}, {"max_attempts": 21}]
)
def test_relay_configuration_is_bounded(kwargs):
    with pytest.raises(ValueError):
        RelayConfig(**kwargs)


def test_consumer_registration_is_validated():
    with pytest.raises(ValueError):
        Consumer("Bad Name", ["job.completed"], lambda c, e: None)
    with pytest.raises(ValueError):
        Consumer("ok", ["no.such.topic"], lambda c, e: None)


# ------------------------------------------------------------------ concurrency


def test_concurrent_relays_deliver_each_event_once_and_lose_none(engines, tenants, pg_urls):
    app, migrator = engines
    a, b = tenants
    ids = [emit(app, a if i % 2 else b) for i in range(60)]
    rec = Recorder("concurrent")
    totals: list = []
    lock = threading.Lock()

    def relay_loop(name: str) -> None:
        engine = make_engine(pg_urls["app"], pool_size=2)
        relay = OutboxRelay(engine, name, RelayConfig(batch=5), consumers=[rec.consumer])
        idle = 0
        try:
            while idle < 3:
                run = relay.run_once()
                with lock:
                    totals.append(run)
                idle = idle + 1 if run.claimed == 0 else 0
                time.sleep(0.01 if run.claimed == 0 else 0)
        finally:
            engine.dispose()

    threads = [threading.Thread(target=relay_loop, args=(f"relay-{i}",)) for i in range(4)]
    for t in threads:
        t.start()
    for t in threads:
        t.join(timeout=120)
    assert sum(r.claimed for r in totals) == 60  # each event claimed exactly once
    assert sum(r.published for r in totals) == 60
    assert sum(r.lease_lost + r.retried + r.dead for r in totals) == 0
    assert sorted(e for e, _, _ in rec.calls) == sorted(ids)  # every event, once each
    assert sum(1 for r in totals if r.claimed) > 1  # the work was actually shared
    with migrator.begin() as c:
        assert (
            c.execute(text("SELECT count(*) FROM outbox WHERE published_at IS NULL")).scalar_one()
            == 0
        )
        assert c.execute(text("SELECT count(*) FROM outbox_consumed")).scalar_one() == 60
    assert effects(migrator, "test.concurrent") == 60


# ------------------------------------------------------------------ producers


def test_producer_rollback_leaves_no_event(engines, tenants):
    app, migrator = engines
    a, _ = tenants
    with pytest.raises(RuntimeError), tenant_tx(app, a) as c:
        c.execute(
            text(
                "INSERT INTO outbox (tenant_id, topic, payload)"
                " VALUES (:t, 'job.completed', '{}'::jsonb)"
            ),
            {"t": a},
        )
        raise RuntimeError("state change failed after the outbox insert")
    with migrator.begin() as c:
        assert c.execute(text("SELECT count(*) FROM outbox")).scalar_one() == 0
    assert OutboxRelay(app, "r", consumers=[]).run_once().claimed == 0


# ------------------------------------------------------------------ tenancy


def test_consumers_run_in_the_events_tenant_context_only(engines, tenants):
    app, _ = engines
    a, b = tenants
    rec = Recorder("tenancy")
    ea = [emit(app, a) for _ in range(2)]
    eb = emit(app, b)
    assert OutboxRelay(app, "r", consumers=[rec.consumer]).run_once().published == 3
    seen = {e: (tenant, visible) for e, tenant, visible in rec.calls}
    assert seen[ea[0]] == (str(a), 2) and seen[ea[1]] == (str(a), 2)
    assert seen[eb] == (str(b), 1)  # B's consumer sees B's single row, none of A's
    with tenant_tx(app, a) as c:
        assert set(c.execute(text("SELECT event_id FROM outbox")).scalars()) == set(ea)
        assert set(c.execute(text("SELECT event_id FROM outbox_consumed")).scalars()) == set(ea)
    with system_tx(app) as c:  # no tenant context: fails closed
        assert c.execute(text("SELECT count(*) FROM outbox")).scalar_one() == 0
        assert c.execute(text("SELECT count(*) FROM outbox_consumed")).scalar_one() == 0


def test_app_role_cannot_forge_or_erase_consumer_records(engines, tenants):
    app, _ = engines
    a, b = tenants
    eb = emit(app, b)
    with pytest.raises(DBAPIError), tenant_tx(app, a) as c:  # RLS WITH CHECK
        c.execute(
            text(
                "INSERT INTO outbox_consumed (consumer, event_id, tenant_id) VALUES ('x', :e, :t)"
            ),
            {"e": eb, "t": b},
        )
    for stmt in ("UPDATE outbox_consumed SET consumer = 'y'", "DELETE FROM outbox_consumed"):
        with pytest.raises(DBAPIError, match="permission denied"), tenant_tx(app, b) as c:
            c.execute(text(stmt))
    with engines[1].begin() as c:
        info = c.execute(
            text(
                "SELECT relrowsecurity, relforcerowsecurity FROM pg_class"
                " WHERE relname = 'outbox_consumed'"
            )
        ).one()
    assert info == (True, True)


# ------------------------------------------------------------------ retention


def test_retention_prunes_only_old_published_rows(engines, tenants):
    app, migrator = engines
    a, _ = tenants
    rec = Recorder("retention")
    old_pub, new_pub, old_pending, old_failed = (emit(app, a) for _ in range(4))
    relay = OutboxRelay(app, "r", RelayConfig(retention_s=7 * 86400), consumers=[rec.consumer])
    with migrator.begin() as c:  # deliver only the two that should end published
        c.execute(
            text(
                "UPDATE outbox SET next_attempt_at = now() + interval '1 h' WHERE event_id IN"
                " (:p, :f)"
            ),
            {"p": old_pending, "f": old_failed},
        )
    assert relay.run_once().published == 2
    with migrator.begin() as c:
        c.execute(
            text(
                "UPDATE outbox SET published_at = now() - interval '10 days',"
                " created_at = now() - interval '10 days' WHERE event_id = :e"
            ),
            {"e": old_pub},
        )
        c.execute(
            text("UPDATE outbox SET created_at = now() - interval '10 days' WHERE event_id = :e"),
            {"e": old_pending},
        )
        c.execute(
            text(
                "UPDATE outbox SET created_at = now() - interval '10 days',"
                " failed_at = now() - interval '10 days', last_error = 'x:BOOM'"
                " WHERE event_id = :e"
            ),
            {"e": old_failed},
        )
    assert relay.prune() == 1
    with migrator.begin() as c:
        left = set(c.execute(text("SELECT event_id FROM outbox")).scalars())
        consumed = set(c.execute(text("SELECT event_id FROM outbox_consumed")).scalars())
    assert left == {new_pub, old_pending, old_failed}
    assert consumed == {new_pub}  # the pruned event's consumer record went with it
    assert relay.prune() == 0


def test_prune_works_in_batches(engines, tenants):
    app, migrator = engines
    a, _ = tenants
    for _ in range(5):
        emit(app, a)
    with migrator.begin() as c:
        c.execute(text("UPDATE outbox SET published_at = now() - interval '2 days'"))
    relay = OutboxRelay(app, "r", RelayConfig(retention_s=86400, prune_batch=2), consumers=[])
    assert relay.prune() == 5


# ------------------------------------------------------------------ io worker integration


def test_io_worker_runs_the_relay_step(engines, tenants, pg_urls, monkeypatch):
    from app.jobs import worker

    app, migrator = engines
    a, _ = tenants
    eid = emit(app, a)
    monkeypatch.setenv("TRACE_DATABASE_URL", pg_urls["app"])
    monkeypatch.delenv("TRACE_OUTBOX_RELAY", raising=False)
    assert worker.main(["--queue", "cpu", "--once"]) == 0
    assert row(migrator, eid).published_at is None  # the cpu worker never relays
    assert worker.main(["--queue", "io", "--once", "--no-relay"]) == 0
    assert row(migrator, eid).published_at is None
    assert worker.main(["--queue", "io", "--once"]) == 0
    assert row(migrator, eid).published_at is not None
    assert effects(migrator, "event.job.completed") == 1


def test_relay_step_is_periodic(engines, tenants):
    app, _ = engines
    a, _ = tenants
    step = RelayStep(OutboxRelay(app, "r", consumers=[]), every_s=60, prune_every_s=60)
    emit(app, a)
    assert step() is True
    emit(app, a)
    assert step() is False  # within the period: not run


def test_metrics_expose_outbox_states(engines, tenants):
    from app.api.v2.jobs_api import job_metrics

    app, _ = engines
    a, _ = tenants
    emit(app, a)
    body = job_metrics(app)
    assert 'trace_outbox_events{state="pending"} 1' in body
    assert 'trace_outbox_oldest_seconds{state="pending"}' in body
