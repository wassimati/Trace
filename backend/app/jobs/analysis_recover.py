"""`analysis.recover`: the deterministic recover analysis on the worker (ENG-05).

Input: one stored incident and the immutable snapshot it was reported on (by content hash).
Workflow: the existing recovery functions, on ENG-01's snapshot engine through
`SnapshotEnginePort`, with nothing re-implemented:

    no action (impact) -> greedy_plan -> search_plans (bounded beam search) -> rank

Output: the evaluated scenarios (no action, greedy, the best `SEARCH_KEEP` search plans),
each with integer-money `ScenarioMetricsV2` and the v1-shaped `ScenarioDetail`, and the
**best evaluated feasible alternative** (`rank`: objective, critical breaches, action count,
total hold, plan id). It is never claimed to be a global optimum: the search is bounded and
`search.exhaustive` is always false.

The workflow itself is `app.engine.recover_run.compute_recover` (ENG-02), shared with replay
(`app.platform.replay`); the job result carries its replay record under `replay`.

Rows and job result commit in the worker's fenced success transaction (`Finalize`).

AI proposals are not part of this handler: `app.jobs` may not import `app.agents`
(architecture rule). Soultane's AI integration adds them as typed, engine-evaluated
candidates (docs/team/ENG05_ANALYSES_GUIDE.md).
"""

from __future__ import annotations

import functools
import time
from typing import Annotated
from uuid import UUID

from pydantic import Field

from app.config import get_settings
from app.domain.v2.analysis import SnapshotHash
from app.domain.v2.common import V2Model
from app.domain.v2.jobs import JobKind
from app.engine.cache_keys import EvaluationCache
from app.engine.recover_run import compute_recover, result_summary
from app.engine.snapshot_engine import SnapshotEngine, SnapshotInvalid
from app.engine.snapshot_port import DetailUnavailable, IncidentNotSupported, engine_incident
from app.jobs.handlers import Cancelled, Finalize, JobContext, JobSpec, PermanentError, register
from app.jobs.metrics import WORKER
from app.platform.analysis_store import RESULT_SCHEMA, AnalysisStore
from app.recovery.ports import EngineInputError

PROGRESS_EVERY = 10
"""A PROGRESS event (one small transaction) every N engine evaluations, at most every 0.25 s.
The cancellation / timeout / lease checkpoint runs before every evaluation."""


@functools.cache
def evaluation_cache() -> EvaluationCache:
    """The worker process's bounded evaluation cache (TRACE_ENGINE_CACHE_ENTRIES, 0 = off).
    Keys include the tenant-scoped snapshot hash, so entries are never shared across tenants."""
    return EvaluationCache(get_settings().trace_engine_cache_entries)


class RecoverJob(V2Model):
    analysis_id: UUID
    incident_uuid: UUID
    snapshot_hash: SnapshotHash
    max_simulations: Annotated[int, Field(ge=10, le=1000, strict=True)] = 100
    """Engine evaluations the beam search may spend (TRACE_ANALYSIS_MAX_SIMULATIONS)."""


def recover(ctx: JobContext, p: RecoverJob, *, ai=None) -> Finalize:
    """The handler, timed for trace_analysis_recover_seconds (PLT-06). `ai` (D-91): an object
    from `app.platform.ai_recover` with `.step` (an ExtraStep) and `.annotate(result, run)`;
    this module never imports the agents itself (architecture rule)."""
    started = time.monotonic()
    try:
        out = _recover(ctx, p, ai)
    except Cancelled:
        WORKER.recover_seconds.observe(time.monotonic() - started, result="cancelled")
        raise
    except Exception:
        WORKER.recover_seconds.observe(time.monotonic() - started, result="error")
        raise
    found = out.result["recommended_plan_id"] is not None
    WORKER.recover_seconds.observe(
        time.monotonic() - started, result="feasible_found" if found else "no_feasible"
    )
    WORKER.engine_evaluations.inc(out.result["search"]["evaluations_used"])
    return out


def _recover(ctx: JobContext, p: RecoverJob, ai=None) -> Finalize:
    store = AnalysisStore(ctx.engine)
    incident, exists = store.incident_and_request(ctx.tenant_id, p.analysis_id)
    if not exists:
        raise PermanentError("ANALYSIS_NOT_FOUND", "the analysis row of this job does not exist")
    if incident is None or incident.incident_uuid != p.incident_uuid:
        raise PermanentError("UNKNOWN_INCIDENT", "the incident of this analysis does not exist")
    snapshot = ctx.load_snapshot(p.snapshot_hash)
    engine = SnapshotEngine()
    try:
        prepared = engine.prepare(snapshot)
    except SnapshotInvalid as exc:
        raise PermanentError("SNAPSHOT_INVALID", str(exc)[:300]) from None
    if prepared.snapshot_hash != p.snapshot_hash:  # load_by_hash re-checked it; belt and braces
        raise PermanentError("SNAPSHOT_HASH_MISMATCH", "snapshot content does not match its hash")
    try:
        inc = engine_incident(incident.draft, p.incident_uuid, snapshot)
    except IncidentNotSupported as exc:
        raise PermanentError(exc.code, str(exc)[:300]) from None

    if ai is not None:
        ai.bind(snapshot)  # the AI step's prompt context needs the snapshot's v1 view
    budget = p.max_simulations
    stage = ["no action"]
    last_report = [0.0]

    def on_evaluation(done: int) -> None:
        ctx.checkpoint()  # Cancelled / JobTimeout / LeaseLost stop the analysis here
        now = time.monotonic()
        if done and done % PROGRESS_EVERY == 0 and now - last_report[0] >= 0.25:
            last_report[0] = now
            ctx.progress(
                min(done / (budget + 2), 0.99),
                f"{stage[0]}: {done} engine evaluations (search budget {budget})",
            )

    def on_stage(name: str) -> None:
        stage[0] = name

    ctx.progress(0.0, "evaluating the incident without action")
    try:
        run = compute_recover(
            engine,
            prepared,
            inc,
            budget,
            on_evaluation=on_evaluation,
            on_stage=on_stage,
            checkpoint=ctx.checkpoint,
            cache=evaluation_cache(),
            extra=None if ai is None else ai.step,
        )
    except DetailUnavailable as exc:
        raise PermanentError("RESULT_CONTRACT_LIMIT", str(exc)[:300]) from None
    except EngineInputError as exc:
        raise PermanentError("ENGINE_INPUT_ERROR", str(exc)[:300]) from None
    ctx.progress(0.99, f"ranking {len(run.unique)} evaluated plans")

    rows = run.rows
    summary = result_summary(run, prepared)
    recommended = summary["recommended_plan_id"]
    engine_version = summary["provenance"]["engine_version"]
    result = {
        "schema": RESULT_SCHEMA,
        "analysis_id": str(p.analysis_id),
        "incident_uuid": str(p.incident_uuid),
        **summary,
    }
    if ai is not None:
        result["ai"] = ai.annotate(run)

    def write(conn) -> None:
        AnalysisStore.write_result(
            conn,
            p.analysis_id,
            rows,
            recommended_plan_id=recommended,
            engine_version=engine_version,
        )

    return Finalize(result, write)


def recover_ai(ctx: JobContext, p: RecoverJob) -> Finalize:
    """analysis.recover_ai (D-91): the AI wiring lives in app.platform.ai_recover and is
    imported only when such a job runs, so deterministic jobs and replays never load the AI
    package (and app.jobs never imports app.agents)."""
    from app.platform.ai_recover import recover_ai as run

    return run(ctx, p)


for _kind, _handler in (
    (JobKind.ANALYSIS_RECOVER, recover),
    (JobKind.ANALYSIS_RECOVER_AI, recover_ai),
):
    register(
        JobSpec(_kind, RecoverJob, _handler, permission="analysis:run", timeout_s=600, direct=False)
    )
