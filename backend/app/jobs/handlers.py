"""Typed job handler registry (PLT-03) and the context a handler receives.

A job kind can run only if it is registered here with a typed payload model. The API refuses
unregistered kinds with 501 at creation time, and the worker fails any unregistered kind
that still reaches it with NOT_IMPLEMENTED. Nothing ever runs code, SQL or function names
taken from a payload.

Writing a handler (see docs/team/JOB_PLATFORM_GUIDE.md):

    class MyPayload(V2Model):
        snapshot_hash: SnapshotHash          # validated and tenant-checked at creation time
        budget: int = 100

    def run(ctx: JobContext, payload: MyPayload) -> dict:
        snapshot = ctx.load_snapshot(payload.snapshot_hash)   # exact, immutable input
        for i in range(payload.budget):
            ...                                                # pure computation
            ctx.progress(i / payload.budget, "evaluating")     # also a cancel checkpoint
        return {"schema": "my.result/1", ...}                  # JSON; money in minor units

    register(JobSpec(JobKind.ANALYSIS_N1_SCAN, MyPayload, run, permission="analysis:run"))

Errors: raise `RetryableError` for transient faults (the job is retried with backoff while
attempts remain) and `PermanentError(code, message)` for faults a retry cannot fix. Any other
exception is treated as permanent (code HANDLER_ERROR): a deterministic computation that
raised once raises again, so blind retries only waste attempts.
"""

from __future__ import annotations

import threading
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Annotated, Any, Literal
from uuid import UUID

from pydantic import BaseModel, Field

from app.domain.v2.analysis import SnapshotHash
from app.domain.v2.common import V2Model
from app.domain.v2.jobs import JobKind
from app.domain.v2.snapshot import WorldSnapshotV2
from app.platform.errors import LeaseLost


class Cancelled(Exception):
    """Raised at a checkpoint after a cancel request; the worker ends the job as cancelled."""


class RetryableError(Exception):
    """A transient fault: retry with backoff while attempts remain."""

    code = "TRANSIENT"


class PermanentError(Exception):
    """A fault a retry cannot fix (invalid input, missing snapshot, broken invariant)."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message


class JobTimeout(PermanentError):
    def __init__(self, seconds: float) -> None:
        super().__init__("TIMEOUT", f"job exceeded its {seconds:.0f} s run-time limit")


@dataclass
class _Signals:
    """Shared between the worker's heartbeat thread and the handler thread."""

    cancel_requested: threading.Event = field(default_factory=threading.Event)
    lease_lost: threading.Event = field(default_factory=threading.Event)


class JobContext:
    """Everything a handler may use. It carries the tenant of the claimed job; repositories
    reached through it run in that tenant's RLS scope only."""

    def __init__(
        self,
        *,
        job_id: UUID,
        tenant_id: UUID,
        kind: str,
        attempt: int,
        max_attempts: int,
        deadline: float,
        timeout_s: float,
        report: Callable[[float, str], bool],
        load_snapshot: Callable[[str], WorldSnapshotV2 | None],
        engine: Any = None,
        signals: _Signals | None = None,
    ) -> None:
        self.job_id = job_id
        self.tenant_id = tenant_id
        self.kind = kind
        self.attempt = attempt
        self.max_attempts = max_attempts
        self.correlation_id = f"job-{job_id}"
        self.engine = engine
        """SQLAlchemy engine (app role) for platform repositories; open tenant_tx(engine,
        ctx.tenant_id) only. None in unit tests that need no database."""
        self._deadline = deadline
        self._timeout_s = timeout_s
        self._report = report
        self._load = load_snapshot
        self._signals = signals or _Signals()

    def checkpoint(self) -> None:
        """Cheap check, safe to call often: raises Cancelled, JobTimeout or LeaseLost."""
        if self._signals.lease_lost.is_set():
            raise LeaseLost("job lease lost", job_id=str(self.job_id))
        if self._signals.cancel_requested.is_set():
            raise Cancelled
        if time.monotonic() > self._deadline:
            raise JobTimeout(self._timeout_s)

    def progress(self, fraction: float, message: str = "") -> None:
        """Records a PROGRESS event (fenced) and acts as a checkpoint. Call it at meaningful
        steps (not in tight loops: each call is one small database transaction)."""
        self.checkpoint()
        if not self._report(fraction, message):
            self._signals.cancel_requested.set()
            raise Cancelled

    def load_snapshot(self, content_hash: str) -> WorldSnapshotV2:
        """The exact immutable snapshot of this tenant with that hash, or PermanentError."""
        snapshot = self._load(content_hash)
        if snapshot is None:
            raise PermanentError("SNAPSHOT_NOT_FOUND", "snapshot not found for this organization")
        return snapshot


@dataclass(frozen=True)
class Finalize:
    """What a handler returns when it also persists domain rows: `write(conn)` runs in the
    worker's fenced success transaction (JobStore.succeed), so the rows, the job result and the
    terminal event commit together, and a worker that lost its lease writes nothing."""

    result: dict[str, Any]
    write: Callable[[Any], None]


Handler = Callable[[JobContext, Any], "dict[str, Any] | Finalize"]


@dataclass(frozen=True)
class JobSpec:
    kind: JobKind
    payload: type[BaseModel]
    handler: Handler
    permission: str
    """Permission the caller needs to create this kind (in addition to the endpoint's)."""
    timeout_s: float = 600
    environments: frozenset[str] | None = None
    """Restrict to these TRACE_ENV values (None = everywhere)."""
    direct: bool = True
    """False: created only by its own endpoint (e.g. POST /analyses creates the analysis row
    and its job together), never through the generic POST /jobs."""

    def allowed_in(self, environment: str) -> bool:
        return self.environments is None or environment in self.environments


REGISTRY: dict[JobKind, JobSpec] = {}


def register(spec: JobSpec) -> JobSpec:
    if spec.kind in REGISTRY and REGISTRY[spec.kind] != spec:
        raise ValueError(f"job kind {spec.kind} is already registered")
    REGISTRY[spec.kind] = spec
    return spec


# --------------------------------------------------------------------------- reference handler


class SmokeEchoPayload(V2Model):
    """Infrastructure reference handler for tests and smoke checks (not a product feature)."""

    message: str = Field(default="", max_length=200)
    steps: Annotated[int, Field(ge=0, le=100, strict=True)] = 2
    step_ms: Annotated[int, Field(ge=0, le=10_000, strict=True)] = 0
    fail: Literal["retryable", "permanent", "crash"] | None = None
    """Fault injection: retryable -> RetryableError, permanent -> PermanentError,
    crash -> an unexpected exception (treated as permanent)."""
    snapshot_hash: SnapshotHash | None = None
    """If set, the handler loads this snapshot (tests tenant-scoped snapshot loading)."""


def smoke_echo(ctx: JobContext, payload: SmokeEchoPayload) -> dict[str, Any]:
    loaded = None
    if payload.snapshot_hash:
        snapshot = ctx.load_snapshot(payload.snapshot_hash)
        loaded = {"snapshot_id": snapshot.snapshot_id, "legs": len(snapshot.legs)}
    for i in range(1, payload.steps + 1):
        if payload.step_ms:
            deadline = time.monotonic() + payload.step_ms / 1000
            while time.monotonic() < deadline:  # sleep in slices so checkpoints stay responsive
                ctx.checkpoint()
                time.sleep(min(0.05, max(0.0, deadline - time.monotonic())))
        ctx.progress(i / (payload.steps + 1), f"step {i}/{payload.steps}")
    if payload.fail == "retryable":
        raise RetryableError("injected transient failure")
    if payload.fail == "permanent":
        raise PermanentError("INJECTED", "injected permanent failure")
    if payload.fail == "crash":
        raise RuntimeError("injected unexpected failure")
    result: dict[str, Any] = {
        "schema": "smoke.echo/1",
        "echo": payload.message,
        "steps": payload.steps,
    }
    if loaded:
        result["snapshot"] = loaded
    return result


register(
    JobSpec(
        JobKind.SMOKE_ECHO,
        SmokeEchoPayload,
        smoke_echo,
        permission="analysis:run",
        timeout_s=120,
        environments=frozenset({"development", "test"}),
    )
)


def _register_platform_handlers() -> None:
    from app.imports import job  # noqa: F401  (registers import.validate, TEN-05)
    from app.jobs import (
        analysis_recover,  # noqa: F401  (registers analysis.recover)
        analysis_reports,  # noqa: F401  (registers analysis.n1_scan, analysis.robustness)
        snapshot_compile,  # noqa: F401  (registers snapshot.compile)
    )
    from app.platform import ai_recover  # noqa: F401  (registers analysis.recover_ai, D-91)


_register_platform_handlers()
