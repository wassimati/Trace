"""Report analyses (`n1_scan`, `robustness`): the platform half of RES-02 / RES-04.

This module runs report analyses as tenant jobs and stores their reports. It contains **no**
resilience algorithm: which failures to scan, which plans and which grid to evaluate are
decided by the registered computation (Aya 2's `app.resilience`, RES-02 / RES-04).

The seam:

    def compute(inputs: ReportInputs) -> VulnerabilityReport | RobustnessReport: ...
    register_report("n1_scan", compute)

Until a computation is registered for a kind, its job kind is not in the job registry:
`POST /analyses` answers 501 NOT_IMPLEMENTED for it (no mock results), `POST /jobs` too, and
a job of that kind that still reaches a worker fails with NOT_IMPLEMENTED. Registration
happens at import time from a fixed list (`_register_module_reports` below), in the API
process and in the worker alike.

What the job does, in order (`_run`):

1. loads the analysis row and, for `robustness`, its incident (tenant_tx, RLS) and checks
   they match the job payload;
2. loads the exact snapshot by content hash (`ctx.load_snapshot`, re-hashed on load) and
   builds the engine incident with `engine_incident` (same rules as recover);
3. calls the computation with `ReportInputs` (checkpoint / progress map to the job context,
   so cancellation, lease loss and the run-time limit stop it);
4. re-validates the returned report as the kind's model, refuses a report computed on another
   snapshot (`REPORT_SNAPSHOT_MISMATCH`: never stored);
5. returns `Finalize`: the job result `{"schema": "analysis.<kind>/1", "origin", "report",
   "provenance"}` and the analysis row's completion commit in the worker's fenced success
   transaction (a worker that lost its lease writes nothing).

Errors are codes with fixed messages, never exception text.
"""

from __future__ import annotations

import threading
from collections.abc import Callable
from dataclasses import dataclass
from typing import Annotated, Any
from uuid import UUID

from pydantic import Field, ValidationError

from app.domain.actions import RecoveryPlan
from app.domain.incident import Incident
from app.domain.v2.analysis import (
    RobustnessReport,
    SafetyEnvelope,
    SnapshotHash,
    VulnerabilityReport,
)
from app.domain.v2.common import EntityId, V2Model
from app.domain.v2.jobs import JobKind
from app.domain.v2.snapshot import WorldSnapshotV2
from app.engine.simulator import ENGINE_VERSION
from app.engine.snapshot_port import IncidentNotSupported, engine_incident
from app.jobs.handlers import (
    REGISTRY,
    Finalize,
    JobContext,
    JobSpec,
    PermanentError,
    register,
)
from app.platform.analysis_store import AnalysisStore, report_schema
from app.recovery.ports import EngineInputError

Report = VulnerabilityReport | RobustnessReport | SafetyEnvelope


@dataclass(frozen=True)
class ReportKind:
    kind: str
    job_kind: JobKind
    model: type[VulnerabilityReport] | type[RobustnessReport] | type[SafetyEnvelope]
    needs_incident: bool
    ticket: str
    owner: str
    needs_plan: bool = False


REPORT_KINDS: dict[str, ReportKind] = {
    "n1_scan": ReportKind(
        "n1_scan", JobKind.ANALYSIS_N1_SCAN, VulnerabilityReport, False, "RES-02", "Aya 2"
    ),
    "robustness": ReportKind(
        "robustness", JobKind.ANALYSIS_ROBUSTNESS, RobustnessReport, True, "RES-04", "Aya 2"
    ),
    "safety_envelope": ReportKind(
        "safety_envelope",
        JobKind.ANALYSIS_SAFETY_ENVELOPE,
        SafetyEnvelope,
        True,
        "RES-03",
        "Aya 2",
        needs_plan=True,
    ),
}


@dataclass(frozen=True)
class ReportInputs:
    """Everything a report computation receives. Pure inputs plus two callbacks."""

    tenant_id: UUID
    analysis_id: UUID
    snapshot: WorldSnapshotV2
    snapshot_hash: str
    """Content hash of `snapshot`; the report's `provenance.snapshot_hash` must equal it."""
    incident: Incident | None
    """The engine incident (`robustness`); None for `n1_scan`."""
    engine_version: str
    """`app.engine.simulator.ENGINE_VERSION`, for the report's provenance."""
    evaluation_budget: int
    """Engine evaluations the computation may spend (TRACE_ANALYSIS_MAX_SIMULATIONS)."""
    checkpoint: Callable[[], None]
    """Call before every engine evaluation: raises when the job is cancelled, timed out or
    lost its lease. Do not catch what it raises."""
    progress: Callable[[float, str], None]
    """A PROGRESS event (SSE) and a checkpoint; one small transaction, so call it at
    meaningful steps only (fraction in [0, 1))."""
    plan: RecoveryPlan | None = None
    """`safety_envelope`: the candidate plan, exactly as its `recover` analysis evaluated it
    (re-evaluated with the same scenario id, state hash and metrics before it is used)."""


Compute = Callable[[ReportInputs], Report]

_COMPUTE: dict[str, Compute] = {}
_lock = threading.Lock()


def register_report(kind: str, compute: Compute) -> None:
    """Registers the computation of a report kind (at import time) and its job kind."""
    if kind not in REPORT_KINDS:
        raise ValueError(f"unknown report kind {kind!r}")
    with _lock:
        if _COMPUTE.get(kind, compute) is not compute:
            raise ValueError(f"report kind {kind} is already registered")
        _COMPUTE[kind] = compute
        register(_SPECS[kind])


def unregister_report(kind: str) -> None:
    """For tests only."""
    with _lock:
        _COMPUTE.pop(kind, None)
        REGISTRY.pop(REPORT_KINDS[kind].job_kind, None)


def compute_for(kind: str) -> Compute | None:
    return _COMPUTE.get(kind)


class ReportJob(V2Model):
    analysis_id: UUID
    snapshot_hash: SnapshotHash
    incident_uuid: UUID | None = None
    max_simulations: Annotated[int, Field(ge=10, le=1000, strict=True)] = 100
    plan_analysis_id: UUID | None = None
    plan_id: EntityId | None = None


def _run(kind: ReportKind, ctx: JobContext, p: ReportJob) -> Finalize:
    compute = compute_for(kind.kind)
    if compute is None:
        raise PermanentError(
            "NOT_IMPLEMENTED",
            f"no {kind.kind} computation is registered ({kind.ticket}, {kind.owner})",
        )
    row = AnalysisStore(ctx.engine).inputs(ctx.tenant_id, p.analysis_id)
    if row is None:
        raise PermanentError("ANALYSIS_NOT_FOUND", "the analysis row of this job does not exist")
    if row.kind != kind.kind or row.snapshot_hash != p.snapshot_hash:
        raise PermanentError("ANALYSIS_MISMATCH", "the analysis row does not match this job")
    if row.incident_uuid != p.incident_uuid or (kind.needs_incident and row.incident is None):
        raise PermanentError("UNKNOWN_INCIDENT", "the incident of this analysis does not exist")

    snapshot = ctx.load_snapshot(p.snapshot_hash)
    incident: Incident | None = None
    if kind.needs_incident:
        assert row.incident is not None and p.incident_uuid is not None
        try:
            incident = engine_incident(row.incident.draft, p.incident_uuid, snapshot)
        except IncidentNotSupported as exc:
            raise PermanentError(exc.code, "the incident cannot be analysed") from None

    plan = _plan(ctx, p) if kind.needs_plan else None
    ctx.progress(0.0, f"computing the {kind.kind} report")
    inputs = ReportInputs(
        tenant_id=ctx.tenant_id,
        analysis_id=p.analysis_id,
        snapshot=snapshot,
        snapshot_hash=p.snapshot_hash,
        incident=incident,
        engine_version=ENGINE_VERSION,
        evaluation_budget=p.max_simulations,
        checkpoint=ctx.checkpoint,
        progress=lambda fraction, message="": ctx.progress(min(max(fraction, 0.0), 0.99), message),
        plan=plan,
    )
    try:
        produced = compute(inputs)
    except EngineInputError:
        raise PermanentError("ENGINE_INPUT_ERROR", "the engine refused the input") from None

    if not isinstance(produced, kind.model):
        raise PermanentError("REPORT_TYPE_MISMATCH", f"{kind.kind} must produce a {kind.model}")
    try:  # model_construct / mutation cannot smuggle an invalid report into storage
        report = kind.model.model_validate(produced.model_dump(mode="json"))
    except ValidationError:
        raise PermanentError("REPORT_INVALID", "the report does not match its schema") from None
    provenance = report.provenance
    if provenance.snapshot_hash != p.snapshot_hash:
        raise PermanentError(
            "REPORT_SNAPSHOT_MISMATCH", "the report was computed on another snapshot"
        )

    result: dict[str, Any] = {
        "schema": report_schema(kind.kind),
        "analysis_id": str(p.analysis_id),
        "origin": provenance.origin.value,
        "report": report.model_dump(mode="json"),
        "provenance": {
            **provenance.model_dump(mode="json"),
            "incident_uuid": None if p.incident_uuid is None else str(p.incident_uuid),
            "evaluation_budget": p.max_simulations,
        },
    }

    def write(conn) -> None:
        AnalysisStore.complete_report(conn, p.analysis_id, kind.kind, provenance.engine_version)

    return Finalize(result, write)


def _plan(ctx: JobContext, p: ReportJob) -> RecoveryPlan:
    """The candidate plan, re-evaluated exactly as its recover analysis stored it."""
    from app.platform.analysis_context import load_context
    from app.platform.errors import TraceDomainError

    if p.plan_analysis_id is None or p.plan_id is None:
        raise PermanentError("UNKNOWN_PLAN", "this analysis needs a plan reference")
    try:
        context = load_context(ctx.engine, ctx.tenant_id, p.plan_analysis_id)
        if context.snapshot_hash != p.snapshot_hash:
            raise PermanentError("UNKNOWN_PLAN", "the plan was evaluated on another snapshot")
        return context.evaluated(p.plan_id).plan
    except TraceDomainError as exc:  # unknown, not succeeded, evaluation or engine changed
        raise PermanentError(exc.code, "the plan cannot be re-evaluated exactly") from None


def _handler(kind: ReportKind) -> Callable[[JobContext, ReportJob], Finalize]:
    def run(ctx: JobContext, payload: ReportJob) -> Finalize:
        return _run(kind, ctx, payload)

    run.__name__ = f"report_{kind.kind}"
    return run


_SPECS: dict[str, JobSpec] = {
    k.kind: JobSpec(
        k.job_kind, ReportJob, _handler(k), permission="analysis:run", timeout_s=600, direct=False
    )
    for k in REPORT_KINDS.values()
}
"""Registered with the job registry only together with a computation (register_report)."""


def _register_module_reports() -> None:
    """The fixed list of modules that register report computations (import side effect).

    Aya 2 (RES-02 / RES-04) adds her module here, e.g.:

        from app.resilience import jobs  # noqa: F401  (registers n1_scan, robustness)

    Registered by Aya 2's `app.resilience.jobs`: n1_scan (RES-02) and robustness (RES-04).
    """
    from app.resilience import jobs  # noqa: F401  (n1_scan, robustness, safety_envelope: Aya 2)


_register_module_reports()
