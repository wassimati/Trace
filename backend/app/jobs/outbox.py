"""Transactional outbox relay with idempotent consumers (PLT-04).

Producers insert an `outbox` row in the same transaction as the state change it describes
(JobStore terminal transitions, SnapshotStore create/activate, DecisionStore approval, the
lease reaper): no dual write. This module delivers those rows to the registered consumers.

Delivery guarantee: **at least once**, never exactly once. A row is delivered until a relay
marks it published; a relay that dies mid-delivery leaves its lease to expire and the row
is claimed again. Consumers make the effect idempotent: `consume` records
`(consumer, event_id)` in `outbox_consumed` in the same transaction as the effect, so a
redelivered event is skipped. A consumer with an external side effect (an e-mail, an HTTP
call) cannot be made exactly-once this way; it should enqueue an io job in its transaction
(idempotency key derived from the event id) and let that job record its own outcome.

Ordering: none guaranteed. Rows are claimed roughly oldest-due first, but retries, dead
letters and concurrent relays reorder delivery, also within one tenant. Consumers must not
rely on order; the payload carries ids to re-read current state.

One delivery = one `tenant_tx` for the event's tenant (forced RLS, the app role):

    fence check   SELECT ... WHERE id AND claim_token = <ours> AND pending FOR UPDATE
                  (no row: the lease was lost and the row re-claimed -> write nothing)
    per consumer  SAVEPOINT; INSERT outbox_consumed ON CONFLICT DO NOTHING; effect; RELEASE
                  (a failing consumer rolls back only its savepoint, siblings keep theirs)
    outcome       all ok -> published_at = now()
                  failure, attempts left -> next_attempt_at = now() + backoff, lease cleared
                  failure, no attempt left or non-retryable -> failed_at (dead letter)

Attempts are counted at claim time, so a relay that crashes on a poison event still uses up
attempts and the row ends in the dead letter (`relay:LEASE_EXPIRED`). Errors are stored as
`<consumer>:<CODE>` only, never exception text.

Registering a consumer (other modules, e.g. notifications):

    def on_decision(conn: Connection, event: OutboxEvent) -> None:
        ...   # runs inside tenant_tx(event.tenant_id); write only through `conn`

    register_consumer(Consumer("notifications.decision", {"decision.approved"}, on_decision))

The consumer name is stored in `outbox_consumed`: never rename a consumer that has run in
production (its events would be delivered to it again under the new name).
"""

from __future__ import annotations

import json
import logging
import os
import re
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any
from uuid import UUID

from sqlalchemy import Connection, Engine, text

from app.jobs.store import backoff_seconds
from app.platform.audit import append_audit
from app.platform.db import system_tx, tenant_tx

log = logging.getLogger("trace.outbox")

TOPICS = frozenset(
    {
        "snapshot.created",
        "incident.reported",
        "job.completed",
        "decision.approved",
        "plan.invalidated",
        "execution.updated",
    }
)
"""The closed topic set of the `outbox.topic` CHECK constraint (migration 0001)."""

_NAME = re.compile(r"^[a-z][a-z0-9_.-]{0,62}$")
_CODE = re.compile(r"^[A-Z][A-Z0-9_]{0,62}$")


@dataclass(frozen=True)
class OutboxEvent:
    id: int
    event_id: UUID
    tenant_id: UUID
    topic: str
    payload: dict[str, Any]
    occurred_at: datetime
    attempt: int
    claim_token: int

    @property
    def correlation_id(self) -> str | None:
        value = self.payload.get("correlation_id")
        return value if isinstance(value, str) else None


class ConsumerError(Exception):
    """Raised by a consumer to report a failure with a TRACE error code. `retryable=False`
    sends the event to the dead letter at once (a retry cannot fix it)."""

    def __init__(self, code: str, *, retryable: bool = True) -> None:
        super().__init__(code)
        self.code = code if _CODE.match(code) else "CONSUMER_ERROR"
        self.retryable = retryable


@dataclass(frozen=True, init=False)
class Consumer:
    name: str
    topics: frozenset[str]
    handle: Callable[[Connection, OutboxEvent], None]

    def __init__(self, name: str, topics: Iterable[str], handle) -> None:
        topics = frozenset(topics)
        if not _NAME.match(name):
            raise ValueError(f"invalid consumer name {name!r}")
        if not topics or not topics <= TOPICS:
            raise ValueError(f"unknown topics {sorted(topics - TOPICS)}")
        object.__setattr__(self, "name", name)
        object.__setattr__(self, "topics", topics)
        object.__setattr__(self, "handle", handle)


CONSUMERS: dict[str, Consumer] = {}
"""Process-wide registry used by the io worker's relay."""


def register_consumer(consumer: Consumer) -> Consumer:
    if consumer.name in CONSUMERS and CONSUMERS[consumer.name] is not consumer:
        raise ValueError(f"consumer {consumer.name!r} is already registered")
    CONSUMERS[consumer.name] = consumer
    return consumer


def consume(conn: Connection, consumer: Consumer, event: OutboxEvent) -> bool:
    """Runs `consumer` once per event id, inside the caller's tenant transaction. Returns
    False (and does nothing) if this consumer already processed the event. The dedupe row
    and the effect commit or roll back together."""
    first = conn.execute(
        text(
            "INSERT INTO outbox_consumed (consumer, event_id, tenant_id) VALUES (:c, :e, :t)"
            " ON CONFLICT (consumer, event_id) DO NOTHING RETURNING event_id"
        ),
        {"c": consumer.name, "e": event.event_id, "t": event.tenant_id},
    ).first()
    if first is None:
        return False
    consumer.handle(conn, event)
    return True


# ------------------------------------------------------------------ built-in consumers


_AUDIT_SUBJECT = {
    "job.completed": ("job", "job_id"),
    "snapshot.created": ("snapshot", "snapshot_uuid"),
}
_AUDIT_FIELDS = ("job_id", "kind", "status", "snapshot_uuid", "content_hash", "activated")


def _audit_fan_out(conn: Connection, event: OutboxEvent) -> None:
    """Appends one hash-chained audit entry per job outcome and snapshot creation or
    activation. decision.approved is not fanned out: its audit entry is written by the
    approval transaction itself."""
    prefix, key = _AUDIT_SUBJECT[event.topic]
    append_audit(
        conn,
        event.tenant_id,
        actor="system:outbox",
        action=f"event.{event.topic}",
        subject=f"{prefix}:{event.payload.get(key, 'unknown')}",
        at=event.occurred_at,
        data={
            "event_id": str(event.event_id),
            **{k: event.payload[k] for k in _AUDIT_FIELDS if k in event.payload},
        },
    )


AUDIT_CONSUMER = register_consumer(
    Consumer("audit.fan-out", ("job.completed", "snapshot.created"), _audit_fan_out)
)


def _register_module_consumers() -> None:
    """Consumers defined in other modules register when imported: add a fixed import of the
    module here, as handlers.py does for job handlers (nothing is imported by name taken
    from configuration). None yet."""


_register_module_consumers()


# ------------------------------------------------------------------ relay


@dataclass(frozen=True)
class RelayConfig:
    lease_s: int = 30
    batch: int = 50
    max_attempts: int = 8
    retention_s: int = 7 * 86400
    prune_batch: int = 1000

    def __post_init__(self) -> None:
        if self.lease_s < 1 or self.batch < 1 or not 1 <= self.max_attempts <= 20:
            raise ValueError("invalid outbox relay configuration")
        if self.retention_s < 0 or self.prune_batch < 1:
            raise ValueError("invalid outbox retention configuration")

    @classmethod
    def from_env(cls) -> RelayConfig:
        env = os.environ
        return cls(
            lease_s=int(env.get("TRACE_OUTBOX_LEASE_S", cls.lease_s)),
            batch=int(env.get("TRACE_OUTBOX_BATCH", cls.batch)),
            max_attempts=int(env.get("TRACE_OUTBOX_MAX_ATTEMPTS", cls.max_attempts)),
            retention_s=int(env.get("TRACE_OUTBOX_RETENTION_S", cls.retention_s)),
            prune_batch=int(env.get("TRACE_OUTBOX_PRUNE_BATCH", cls.prune_batch)),
        )


@dataclass
class RelayRun:
    claimed: int = 0
    published: int = 0
    retried: int = 0
    dead: int = 0
    lease_lost: int = 0
    outcomes: dict[UUID, str] = field(default_factory=dict)


class _LeaseLost(Exception):
    pass


class OutboxRelay:
    """Claims due outbox rows and delivers each to the consumers of its topic.

    `consumers=None` uses the process registry (`CONSUMERS`) at delivery time."""

    def __init__(
        self,
        engine: Engine,
        worker: str,
        cfg: RelayConfig | None = None,
        consumers: Iterable[Consumer] | None = None,
        *,
        backoff: Callable[[int], float] = backoff_seconds,
    ) -> None:
        self.engine, self.worker = engine, worker
        self.cfg = cfg or RelayConfig()
        self._consumers = None if consumers is None else list(consumers)
        self.backoff = backoff

    def consumers_for(self, topic: str) -> list[Consumer]:
        pool = CONSUMERS.values() if self._consumers is None else self._consumers
        return sorted((c for c in pool if topic in c.topics), key=lambda c: c.name)

    def claim(self, limit: int | None = None) -> list[OutboxEvent]:
        with system_tx(self.engine) as conn:
            rows = conn.execute(
                text("SELECT * FROM trace_claim_outbox(:w, :l, :n, :m)"),
                {
                    "w": self.worker[:200],
                    "l": self.cfg.lease_s,
                    "n": limit or self.cfg.batch,
                    "m": self.cfg.max_attempts,
                },
            ).all()
        return [
            OutboxEvent(
                id=r.id,
                event_id=r.event_id,
                tenant_id=r.tenant_id,
                topic=r.topic,
                payload=r.payload if isinstance(r.payload, dict) else json.loads(r.payload),
                occurred_at=r.occurred_at,
                attempt=r.attempts,
                claim_token=r.claim_token,
            )
            for r in rows
        ]

    def deliver(self, event: OutboxEvent) -> str:
        """Delivers one claimed event (fenced). Returns `published`, `retry:<error>`,
        `dead:<error>` or `lease_lost`."""
        try:
            with tenant_tx(self.engine, event.tenant_id) as conn:
                return self._deliver(conn, event)
        except _LeaseLost:
            return "lease_lost"

    def _deliver(self, conn: Connection, event: OutboxEvent) -> str:
        owned = conn.execute(
            text(
                "SELECT id FROM outbox WHERE id = :i AND claim_token = :k"
                " AND published_at IS NULL AND failed_at IS NULL FOR UPDATE"
            ),
            {"i": event.id, "k": event.claim_token},
        ).first()
        if owned is None:
            raise _LeaseLost
        failure: tuple[str, bool] | None = None
        for consumer in self.consumers_for(event.topic):
            savepoint = conn.begin_nested()
            try:
                consume(conn, consumer, event)
                savepoint.commit()
            except Exception as exc:  # never store exception text: codes only
                savepoint.rollback()
                code = exc.code if isinstance(exc, ConsumerError) else "CONSUMER_ERROR"
                retryable = exc.retryable if isinstance(exc, ConsumerError) else True
                if not isinstance(exc, ConsumerError):
                    log.exception("outbox consumer %s failed on %s", consumer.name, event.event_id)
                if failure is None or (failure[1] and not retryable):
                    failure = (f"{consumer.name}:{code}", retryable)
        params = {"i": event.id}
        if failure is None:
            conn.execute(
                text(
                    "UPDATE outbox SET published_at = now(), lease_owner = NULL,"
                    " lease_expires_at = NULL, last_error = NULL WHERE id = :i"
                ),
                params,
            )
            return "published"
        error, retryable = failure
        if retryable and event.attempt < self.cfg.max_attempts:
            conn.execute(
                text(
                    "UPDATE outbox SET next_attempt_at = now() + make_interval(secs => :b),"
                    " lease_owner = NULL, lease_expires_at = NULL, last_error = :e WHERE id = :i"
                ),
                {**params, "b": self.backoff(event.attempt), "e": error},
            )
            return f"retry:{error}"
        conn.execute(
            text(
                "UPDATE outbox SET failed_at = now(), lease_owner = NULL,"
                " lease_expires_at = NULL, last_error = :e WHERE id = :i"
            ),
            {**params, "e": error},
        )
        return f"dead:{error}"

    def run_once(self) -> RelayRun:
        """Claims one batch and delivers it. A delivery that fails on the database leaves its
        lease to expire (the row is claimed again later)."""
        run = RelayRun()
        events = self.claim()
        run.claimed = len(events)
        for event in events:
            outcome = self.deliver(event)
            run.outcomes[event.event_id] = outcome
            kind = outcome.split(":", 1)[0]
            if kind == "published":
                run.published += 1
            elif kind == "retry":
                run.retried += 1
            elif kind == "dead":
                run.dead += 1
            else:
                run.lease_lost += 1
            if kind != "published":
                _log(
                    "outbox." + kind,
                    event_id=event.event_id,
                    topic=event.topic,
                    attempt=event.attempt,
                    error=outcome.split(":", 1)[1] if ":" in outcome else None,
                    worker=self.worker,
                )
        return run

    def prune(self) -> int:
        """Deletes published rows older than `retention_s` (and their consumer records), in
        batches of `prune_batch`. Pending and dead-letter rows are never deleted."""
        total = 0
        while True:
            with system_tx(self.engine) as conn:
                n = conn.execute(
                    text("SELECT trace_prune_outbox(:s, :n)"),
                    {"s": self.cfg.retention_s, "n": self.cfg.prune_batch},
                ).scalar_one()
            total += n
            if n < self.cfg.prune_batch:
                return total

    def stats(self) -> list[tuple[str, int, float | None]]:
        """(state, count, oldest age in s) for pending / published / failed, no tenant ids."""
        return outbox_stats(self.engine)


def outbox_stats(engine: Engine) -> list[tuple[str, int, float | None]]:
    with system_tx(engine) as conn:
        rows = conn.execute(text("SELECT * FROM trace_outbox_stats()")).all()
    return [(r.state, r.events, r.oldest_s) for r in rows]


def _log(event: str, **fields: Any) -> None:
    log.info(json.dumps({"event": event, **fields}, default=str, sort_keys=True))
