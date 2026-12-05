"""Worker process: `python -m app.jobs.worker --queue cpu|io [--once]`.

Loop: recover expired leases -> claim one job (SKIP LOCKED) -> run its handler inside a
tenant-scoped context -> persist result/progress with the fencing token. CPU and I/O queues run
in separate processes so they scale independently. Requires TRACE_DATABASE_URL (app role).
"""

from __future__ import annotations

import argparse
import logging
import os
import socket
import sys
import time

from app.domain.v2.jobs import JobQueue
from app.jobs.handlers import HANDLERS, Cancelled, JobContext
from app.jobs.store import Claim, JobStore
from app.platform.db import make_engine
from app.platform.errors import LeaseLost

log = logging.getLogger("trace.worker")


def run_one(store: JobStore, queue: JobQueue, worker: str) -> bool:
    """Claims and runs at most one job. Returns True when a job was processed."""
    store.requeue_expired()
    claim: Claim | None = store.claim(queue, worker)
    if claim is None:
        return False
    handler = HANDLERS.get(claim.kind)
    try:
        if handler is None:
            store.fail(claim, "NOT_IMPLEMENTED", f"no handler for {claim.kind}", retryable=False)
            return True
        ctx = JobContext(lambda f, m: store.progress(claim, f, m))
        result = handler(ctx, claim.payload)
        store.succeed(claim, result)
    except Cancelled:
        store.cancelled(claim)
    except LeaseLost:
        log.warning("lease lost for job %s; another worker owns it", claim.job_id)
    except Exception as exc:  # never persist stack traces or provider text
        store.fail(claim, "HANDLER_ERROR", type(exc).__name__, retryable=True)
    return True


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--queue", choices=[q.value for q in JobQueue], required=True)
    parser.add_argument("--once", action="store_true", help="process at most one job and exit")
    parser.add_argument("--poll", type=float, default=1.0)
    args = parser.parse_args(argv)
    url = os.environ.get("TRACE_DATABASE_URL")
    if not url:
        print("Set TRACE_DATABASE_URL (app role).", file=sys.stderr)
        return 2
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    store = JobStore(make_engine(url))
    worker = f"{socket.gethostname()}:{os.getpid()}:{args.queue}"
    queue = JobQueue(args.queue)
    log.info("worker %s started", worker)
    while True:
        did = run_one(store, queue, worker)
        if args.once:
            return 0
        if not did:
            time.sleep(args.poll)


if __name__ == "__main__":
    sys.exit(main())
