"""Worker process: `python -m app.jobs.worker --queue cpu|io [--once]` (PLT-03).

One process runs one job at a time; scale by running more processes (CPU work is not made
parallel by asyncio). Loop:

    recover expired leases (at most every --reap-every s)
    claim one job (SKIP LOCKED, lease + fencing token, per-tenant running cap)
    validate its payload against the registered model   -> invalid: FAILED, no retry
    run the handler; a heartbeat thread renews the lease every lease/3 s and relays cancel
    requests; a lost lease stops all further writes (fencing)
    persist: succeeded | retry (backoff + jitter) | failed | cancelled

Outbox relay (PLT-04, app/jobs/outbox.py): the io worker also runs the relay as a periodic
step of its loop (every --relay-every s, one batch of at most TRACE_OUTBOX_BATCH events)
and prunes published rows older than TRACE_OUTBOX_RETENTION_S (every --prune-every s).
Disable with --no-relay or TRACE_OUTBOX_RELAY=0. The cpu worker never relays.

Shutdown: SIGTERM/SIGINT finish the current job, then exit (the lease protects the job if
the process is killed instead). A process that dies mid-job leaves a running job whose lease
expires; any worker's reaper then retries it (or fails it with LEASE_EXPIRED when no attempt
is left). The handler of a dead attempt may have run partly: handlers must keep side effects
idempotent (pure computations are).

Requires TRACE_DATABASE_URL (the non-owner app role). Logs are one JSON object per line.
"""

from __future__ import annotations

import argparse
import json
import logging
import os
import signal
import socket
import sys
import threading
import time
from dataclasses import dataclass
from typing import Any

from pydantic import ValidationError
from sqlalchemy.exc import DBAPIError, OperationalError

from app.domain.v2.jobs import JobKind, JobQueue, JobStatus
from app.jobs.handlers import (
    REGISTRY,
    Cancelled,
    Finalize,
    JobContext,
    PermanentError,
    RetryableError,
    _Signals,
)
from app.jobs.outbox import OutboxRelay, RelayConfig
from app.jobs.store import Claim, JobStore
from app.platform.db import make_engine
from app.platform.errors import LeaseLost
from app.platform.snapshot_store import SnapshotStore

log = logging.getLogger("trace.worker")


@dataclass(frozen=True)
class WorkerConfig:
    lease_s: int = 30
    tenant_cap: int = 4
    reap_every_s: float = 5.0
    environment: str = "development"


def _log(event: str, **fields: Any) -> None:
    log.info(json.dumps({"event": event, **fields}, default=str, sort_keys=True))


class _Heartbeat(threading.Thread):
    """Renews the lease while the handler runs and relays cancel requests. It stops renewing
    after the job's deadline (plus one lease), so a hung handler loses its lease and the job
    is recovered by the reaper instead of being kept alive forever."""

    def __init__(self, store: JobStore, claim: Claim, cfg: WorkerConfig, signals, stop_at):
        super().__init__(daemon=True, name=f"heartbeat-{claim.job_id}")
        self.store, self.claim, self.cfg, self.signals = store, claim, cfg, signals
        self.stop_at = stop_at
        self.done = threading.Event()

    def run(self) -> None:
        interval = max(self.cfg.lease_s / 3, 0.2)
        while not self.done.wait(interval):
            if time.monotonic() > self.stop_at:
                return
            try:
                state = self.store.heartbeat(self.claim, self.cfg.lease_s)
            except LeaseLost:
                self.signals.lease_lost.set()
                return
            except (OperationalError, DBAPIError):
                continue  # transient: the lease has slack (3 beats per lease)
            if state.cancel_requested:
                self.signals.cancel_requested.set()


def run_one(
    store: JobStore,
    queue: JobQueue,
    worker: str,
    cfg: WorkerConfig | None = None,
    *,
    reap: bool = True,
) -> bool:
    """Claims and runs at most one job. Returns True when a job was claimed."""
    cfg = cfg or WorkerConfig()
    if reap:
        store.requeue_expired()
    claim = store.claim(queue, worker, cfg.lease_s, cfg.tenant_cap)
    if claim is None:
        return False
    started = time.monotonic()
    base = {
        "job_id": claim.job_id,
        "kind": claim.kind,
        "attempt": claim.attempt,
        "worker": worker,
        "queue": queue.value,
    }
    _log("job.claimed", **base)
    outcome = _execute(store, claim, cfg)
    _log(
        "job.finished",
        **base,
        outcome=outcome,
        duration_ms=round(1000 * (time.monotonic() - started)),
    )
    return True


def _execute(store: JobStore, claim: Claim, cfg: WorkerConfig) -> str:
    try:
        spec = REGISTRY.get(JobKind(claim.kind))
    except ValueError:
        spec = None
    try:
        if spec is None or not spec.allowed_in(cfg.environment):
            store.fail(claim, "NOT_IMPLEMENTED", f"no handler for {claim.kind}", retryable=False)
            return "failed:NOT_IMPLEMENTED"
        try:
            payload = spec.payload.model_validate(claim.payload)
        except ValidationError:
            store.fail(
                claim, "INVALID_PAYLOAD", "payload does not match its schema", retryable=False
            )
            return "failed:INVALID_PAYLOAD"

        signals = _Signals()
        deadline = time.monotonic() + spec.timeout_s
        snapshots = SnapshotStore(store.engine)
        ctx = JobContext(
            job_id=claim.job_id,
            tenant_id=claim.tenant_id,
            kind=claim.kind,
            attempt=claim.attempt,
            max_attempts=claim.max_attempts,
            deadline=deadline,
            timeout_s=spec.timeout_s,
            report=lambda f, m: store.progress(claim, f, m),
            load_snapshot=lambda h: snapshots.load_by_hash(claim.tenant_id, h),
            engine=store.engine,
            signals=signals,
        )
        beat = _Heartbeat(store, claim, cfg, signals, deadline + cfg.lease_s)
        beat.start()
        try:
            result = spec.handler(ctx, payload)
        finally:
            beat.done.set()
            beat.join(timeout=5)
        if isinstance(result, Finalize):  # domain rows commit with the result, fenced
            store.succeed(claim, result.result, result.write)
        else:
            store.succeed(claim, result)  # fenced: raises LeaseLost if the lease was lost
        return "succeeded"
    except Cancelled:
        try:
            store.cancelled(claim)
        except LeaseLost:
            return "lease_lost"
        return "cancelled"
    except LeaseLost:
        _log("job.lease_lost", job_id=claim.job_id, attempt=claim.attempt)
        return "lease_lost"
    except PermanentError as exc:
        return _fail(store, claim, exc.code, exc.message, retryable=False)
    except (RetryableError, OperationalError, TimeoutError, ConnectionError) as exc:
        # only our RetryableError carries a TRACE code (SQLAlchemy's `.code` is a doc link id)
        code = exc.code if isinstance(exc, RetryableError) else "TRANSIENT"
        return _fail(store, claim, code, type(exc).__name__, retryable=True)
    except Exception as exc:  # never persist stack traces or provider text
        log.exception("handler error in job %s", claim.job_id)
        return _fail(store, claim, "HANDLER_ERROR", type(exc).__name__, retryable=False)


def _fail(store: JobStore, claim: Claim, code: str, message: str, *, retryable: bool) -> str:
    try:
        status = store.fail(claim, code, message, retryable=retryable)
    except LeaseLost:
        return "lease_lost"
    return f"{status.value}:{code}" if status != JobStatus.QUEUED else f"retry:{code}"


class RelayStep:
    """The relay as a periodic step of the io worker loop. Returns True when it delivered
    something (the loop then polls again without sleeping)."""

    def __init__(self, relay: OutboxRelay, every_s: float, prune_every_s: float) -> None:
        self.relay, self.every_s, self.prune_every_s = relay, every_s, prune_every_s
        self._last_run = self._last_prune = float("-inf")

    def __call__(self) -> bool:
        now = time.monotonic()
        if now - self._last_prune >= self.prune_every_s:
            self._last_prune = now
            pruned = self.relay.prune()
            if pruned:
                _log("outbox.pruned", rows=pruned, worker=self.relay.worker)
        if now - self._last_run < self.every_s:
            return False
        self._last_run = now
        run = self.relay.run_once()
        if run.claimed:
            _log(
                "outbox.relayed",
                claimed=run.claimed,
                published=run.published,
                retried=run.retried,
                dead=run.dead,
                lease_lost=run.lease_lost,
                worker=self.relay.worker,
            )
        return run.claimed > 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--queue", choices=[q.value for q in JobQueue], required=True)
    parser.add_argument("--once", action="store_true", help="process at most one job and exit")
    parser.add_argument("--poll", type=float, default=1.0, help="idle poll interval (s)")
    parser.add_argument("--lease", type=int, default=int(os.environ.get("TRACE_JOB_LEASE_S", 30)))
    parser.add_argument(
        "--tenant-cap", type=int, default=int(os.environ.get("TRACE_JOB_TENANT_CAP", 4))
    )
    parser.add_argument("--reap-every", type=float, default=5.0)
    parser.add_argument(
        "--no-relay", action="store_true", help="io queue: do not run the outbox relay"
    )
    parser.add_argument("--relay-every", type=float, default=1.0, help="outbox relay period (s)")
    parser.add_argument(
        "--prune-every", type=float, default=600.0, help="outbox retention period check (s)"
    )
    args = parser.parse_args(argv)
    url = os.environ.get("TRACE_DATABASE_URL")
    if not url:
        print("Set TRACE_DATABASE_URL (app role).", file=sys.stderr)
        return 2
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    cfg = WorkerConfig(
        lease_s=args.lease,
        tenant_cap=args.tenant_cap,
        reap_every_s=args.reap_every,
        environment=os.environ.get("TRACE_ENV", "development"),
    )
    store = JobStore(make_engine(url, pool_size=2))
    worker = f"{socket.gethostname()}:{os.getpid()}:{args.queue}"
    queue = JobQueue(args.queue)
    stopping = threading.Event()
    relay_step: RelayStep | None = None
    if (
        queue == JobQueue.IO
        and not args.no_relay
        and os.environ.get("TRACE_OUTBOX_RELAY", "1") != "0"
    ):
        relay_step = RelayStep(
            OutboxRelay(store.engine, worker, RelayConfig.from_env()),
            args.relay_every,
            args.prune_every,
        )

    def _stop(signum, _frame):
        _log("worker.stopping", worker=worker, signal=signum)
        stopping.set()

    signal.signal(signal.SIGTERM, _stop)
    signal.signal(signal.SIGINT, _stop)
    _log(
        "worker.started",
        worker=worker,
        lease_s=cfg.lease_s,
        tenant_cap=cfg.tenant_cap,
        outbox_relay=relay_step is not None,
    )
    last_reap = 0.0
    while not stopping.is_set():
        reap = time.monotonic() - last_reap >= cfg.reap_every_s
        if reap:
            last_reap = time.monotonic()
        try:
            relayed = relay_step() if relay_step is not None else False
            did = run_one(store, queue, worker, cfg, reap=reap) or relayed
        except (OperationalError, DBAPIError):
            log.warning(json.dumps({"event": "worker.db_unavailable", "worker": worker}))
            did = False
            stopping.wait(min(args.poll * 5, 10))
        if args.once:
            break
        if not did:
            stopping.wait(args.poll)
    _log("worker.stopped", worker=worker)
    return 0


if __name__ == "__main__":
    sys.exit(main())
