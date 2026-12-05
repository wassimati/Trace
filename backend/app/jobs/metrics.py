"""Worker-process metrics (PLT-06).

Each worker is its own OS process (possibly on its own host), so these counters live in the
process that does the work and are exposed by that process only, on an opt-in port
(TRACE_WORKER_METRICS_PORT, see app.platform.metrics_server). Prometheus scrapes every worker
as a separate target and aggregates with sum()/rate(). The API's /metrics does NOT contain
these counters; it reports queue state read from PostgreSQL instead.

Labels are closed sets only: queue (cpu|io), kind (JobKind values, anything else -> other),
outcome and result (fixed vocabularies below). No tenant, job or user identifier and no error
text ever becomes a label.
"""

from __future__ import annotations

from collections.abc import Callable

from app.domain.v2.jobs import QUEUE_OF, JobKind, JobQueue
from app.platform.metrics import JOB_BUCKETS, Counter, Gauge, Histogram, MetricSet

QUEUES = frozenset(q.value for q in JobQueue)
KINDS = frozenset(k.value for k in JobKind)
OUTCOMES = frozenset({"succeeded", "failed", "cancelled", "retried", "lease_lost"})
HEARTBEAT_RESULTS = frozenset({"ok", "lease_lost", "error"})
RECOVER_RESULTS = frozenset({"feasible_found", "no_feasible", "cancelled", "error"})

_Q = {"queue": QUEUES}
_QK = {"queue": QUEUES, "kind": KINDS}


class WorkerMetrics(MetricSet):
    def __init__(self) -> None:
        super().__init__()
        self.enabled = False
        """True when this process exposes metrics; extra measurement queries run only then."""
        self.pool_probe: Callable[[], dict[str, int]] | None = None
        r = self
        self.started = Gauge(
            "trace_worker_start_time_seconds",
            "Unix time this worker process started.",
            ("queue",),
            allowed=_Q,
            registry=r,
        )
        self.last_poll = Gauge(
            "trace_worker_last_poll_timestamp_seconds",
            "Unix time of this worker's last completed poll of its queue.",
            ("queue",),
            allowed=_Q,
            registry=r,
        )
        self.busy = Gauge(
            "trace_worker_busy",
            "1 while this worker runs a job, else 0.",
            ("queue",),
            allowed=_Q,
            registry=r,
        )
        self.claims = Counter(
            "trace_worker_claims_total",
            "Jobs claimed by this worker.",
            ("queue", "kind"),
            allowed=_QK,
            registry=r,
        )
        self.finished = Counter(
            "trace_worker_jobs_finished_total",
            "Job attempts finished by this worker, by outcome (retried = back to queued with"
            " backoff; lease_lost = fenced out after the lease expired).",
            ("queue", "kind", "outcome"),
            allowed={**_QK, "outcome": OUTCOMES},
            registry=r,
        )
        self.duration = Histogram(
            "trace_worker_job_duration_seconds",
            "Wall time of one job attempt in this worker (claim to final write).",
            ("queue", "kind"),
            allowed=_QK,
            buckets=JOB_BUCKETS,
            registry=r,
        )
        self.queue_wait = Histogram(
            "trace_worker_queue_wait_seconds",
            "Time a job was claimable before this worker claimed it"
            " (claim time - max(created_at, run_after)).",
            ("queue", "kind"),
            allowed=_QK,
            buckets=JOB_BUCKETS,
            registry=r,
        )
        self.heartbeats = Counter(
            "trace_worker_heartbeats_total",
            "Lease renewals attempted by this worker, by result.",
            ("queue", "result"),
            allowed={**_Q, "result": HEARTBEAT_RESULTS},
            registry=r,
        )
        self.recovered = Counter(
            "trace_worker_expired_leases_recovered_total",
            "Expired leases this worker's reaper re-queued, cancelled or failed.",
            ("queue",),
            allowed=_Q,
            registry=r,
        )
        self.db_errors = Counter(
            "trace_worker_db_errors_total",
            "Polls that failed because the database was unavailable.",
            ("queue",),
            allowed=_Q,
            registry=r,
        )
        self.recover_seconds = Histogram(
            "trace_analysis_recover_seconds",
            "analysis.recover handler time (engine evaluations, search and ranking; excludes"
            " the final database write), by result.",
            ("result",),
            allowed={"result": RECOVER_RESULTS},
            buckets=JOB_BUCKETS,
            registry=r,
        )
        self.engine_evaluations = Counter(
            "trace_analysis_engine_evaluations_total",
            "Deterministic engine evaluations spent by analysis.recover in this worker.",
            registry=r,
        )

    def prime(self, queue: str) -> None:
        """Creates every series this worker can produce at zero (its queue's kinds only), so
        Prometheus sees the first claim, failure or retry as an increase."""
        kinds = sorted(k.value for k, q in QUEUE_OF.items() if q.value == queue)
        for kind in kinds:
            self.claims.touch(queue=queue, kind=kind)
            self.duration.touch(queue=queue, kind=kind)
            self.queue_wait.touch(queue=queue, kind=kind)
            for outcome in sorted(OUTCOMES):
                self.finished.touch(queue=queue, kind=kind, outcome=outcome)
        for result in sorted(HEARTBEAT_RESULTS):
            self.heartbeats.touch(queue=queue, result=result)
        self.recovered.touch(queue=queue)
        self.db_errors.touch(queue=queue)
        if JobKind.ANALYSIS_RECOVER.value in kinds:
            for result in sorted(RECOVER_RESULTS):
                self.recover_seconds.touch(result=result)
            self.engine_evaluations.touch()

    def outcome(self, raw: str) -> str:
        """Maps the worker's internal outcome string ('failed:CODE', 'retry:CODE', ...) to the
        closed outcome label; the error code is not used as a label."""
        head = raw.split(":", 1)[0]
        return {"retry": "retried", "queued": "retried"}.get(head, head)

    def render(self) -> str:
        text = super().render()
        probe = self.pool_probe
        if probe is None:
            return text
        try:
            pool = probe()
        except Exception:
            return text
        lines = [
            "# HELP trace_db_pool_connections Connections of this process's database pool.",
            "# TYPE trace_db_pool_connections gauge",
        ]
        lines += [f'trace_db_pool_connections{{state="{k}"}} {v}' for k, v in sorted(pool.items())]
        return text + "\n".join(lines) + "\n"


WORKER = WorkerMetrics()
"""The process-wide worker registry (one worker loop per process)."""
