"""Replay a stored recover analysis without calling any model (ENG-02).

    outcome = replay_analysis(engine, tenant_id, analysis_id).outcome
    outcome.status   # IDENTICAL | DIFFERENT | RESIMULATED
    outcome.label    # "re-simulated with engine vX ..." when the engine version differs

Reads (one read-only tenant transaction) the analysis, its job result with the replay record
(`result.replay`, schema trace.replay/1) and its stored scenarios; loads the immutable snapshot
by content hash; re-runs the deterministic workflow (app.engine.recover_run, the code the worker
ran) with the recorded incident, engine settings and run settings; and compares:

* the replay record (snapshot, incident, engine settings, run settings, the digest of every
  evaluation in order, kept scenarios with scenario ids and state hashes, recommendation);
* every stored scenario row (ids, plan, source, feasibility, rank, integer metrics, unchecked
  loads and the full v1-shaped detail, including the state hash), byte for byte as JSON;
* the engine-derived fields of the stored job result (search counts, provenance, ...).

It writes nothing, enqueues nothing and emits no notification or outbox event. It never imports
app.agents. Runs whose record holds LLM outputs are refused here (`LLM_OUTPUTS_PRESENT`): the
analysis worker never records any, and the AI path replays through its own orchestrator
(docs/architecture/snapshot-v2.md, "LLM outputs").
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from typing import Any
from uuid import UUID

from pydantic import TypeAdapter
from sqlalchemy import Engine, text

from app.domain.incident import Incident
from app.engine.cache_keys import EvaluationCache, incident_hash
from app.engine.recover_run import RecoverRun, compute_recover, result_summary
from app.engine.replay import ReplayOutcome, ReplayRecord, compare, incident_json, outcome
from app.engine.simulator import ENGINE_VERSION, DeterministicEngine
from app.engine.snapshot_engine import SnapshotEngine
from app.engine.snapshot_port import engine_incident
from app.platform.db import tenant_tx
from app.platform.errors import TraceDomainError
from app.platform.incident_store import IncidentStore
from app.platform.snapshot_store import SnapshotStore


class ReplayUnavailable(TraceDomainError):
    status, code = 409, "REPLAY_UNAVAILABLE"

    def __init__(self, reason: str, message: str) -> None:
        super().__init__(message, reason=reason)
        self.reason = reason


@dataclass(frozen=True)
class AnalysisReplay:
    outcome: ReplayOutcome
    run: RecoverRun


_INCIDENT: TypeAdapter[Incident] = TypeAdapter(Incident)
_ROW_FIELDS = ("scenario_id", "plan_id", "source", "feasible", "rank", "metrics", "unchecked")


def replay_analysis(
    engine: Engine,
    tenant_id: UUID,
    analysis_id: UUID,
    *,
    cache: EvaluationCache | None = None,
) -> AnalysisReplay:
    with tenant_tx(engine, tenant_id) as conn:
        row = conn.execute(
            text(
                "SELECT a.snapshot_hash, a.incident_id, a.engine_version, a.completed_at,"
                " j.result FROM analyses a JOIN jobs j ON j.id = a.job_id WHERE a.id = :a"
            ),
            {"a": analysis_id},
        ).first()
        if row is None:
            raise ReplayUnavailable("ANALYSIS_NOT_FOUND", "analysis not found")
        if row.completed_at is None or not row.result:
            raise ReplayUnavailable("ANALYSIS_NOT_COMPLETED", "the analysis has no result yet")
        stored_rows = conn.execute(
            text(
                "SELECT scenario_id, position, plan_id, source, feasible, rank, metrics,"
                " unchecked, detail FROM analysis_scenarios WHERE analysis_id = :a"
                " ORDER BY position"
            ),
            {"a": analysis_id},
        ).all()
        incident_row = IncidentStore.get_in(conn, row.incident_id)

    stored_result: dict[str, Any] = row.result
    if "replay" not in stored_result:
        raise ReplayUnavailable("NO_REPLAY_RECORD", "the analysis predates replay records (ENG-02)")
    record = ReplayRecord.model_validate(stored_result["replay"])
    extra = None
    if record.llm_outputs:  # AI-assisted analysis (D-91): stored model outputs, no provider
        extra = record  # resolved below, once the snapshot is loaded
    if record.snapshot_hash != row.snapshot_hash:
        raise ReplayUnavailable("RECORD_MISMATCH", "replay record names another snapshot")

    snapshot = SnapshotStore(engine).load_by_hash(tenant_id, record.snapshot_hash)
    if snapshot is None:
        raise ReplayUnavailable("SNAPSHOT_NOT_FOUND", "the analysed snapshot is not stored")
    if extra is not None:
        extra = _stored_ai_step(record, snapshot)
    snapshot_engine = SnapshotEngine(DeterministicEngine(**json.loads(record.engine_settings)))
    prepared = snapshot_engine.prepare(snapshot)
    inc = _INCIDENT.validate_python(record.incident)  # any kind, by its `type` field

    diffs: list[str] = []
    if incident_hash(inc) != record.incident_hash:
        diffs.append("incident_hash: the recorded incident does not match its hash")
    if incident_row is not None:
        rebuilt = engine_incident(incident_row.draft, incident_row.incident_uuid, snapshot)
        if incident_json(rebuilt) != record.incident:
            diffs.append("incident: the stored incident no longer gives the recorded incident")

    run = compute_recover(
        snapshot_engine,
        prepared,
        inc,
        record.run.max_simulations,
        cache=cache,
        beam_width=record.run.beam_width,
        depth=record.run.depth,
        keep=record.run.keep,
        extra=extra,
    )

    diffs += list(compare(record, run.record).differences)
    diffs += _compare_rows(stored_rows, run)
    summary = result_summary(run, prepared)
    for key, value in summary.items():
        if key != "replay" and stored_result.get(key) != value:
            diffs.append(f"result.{key}: {stored_result.get(key)!r} != {value!r}"[:300])

    return AnalysisReplay(
        outcome(
            record.engine_version,
            ENGINE_VERSION,
            diffs,
            engine_runs=run.port.engine_runs,
            evaluations=run.port.count,
        ),
        run,
    )


def _compare_rows(stored, run: RecoverRun) -> list[str]:
    diffs: list[str] = []
    if len(stored) != len(run.rows):
        diffs.append(f"scenario count: {len(stored)} != {len(run.rows)}")
    for old, new in zip(stored, run.rows, strict=False):
        fresh = {
            "scenario_id": new.scenario_id,
            "plan_id": new.plan_id,
            "source": new.source,
            "feasible": new.feasible,
            "rank": new.rank,
            "metrics": new.metrics.model_dump(mode="json"),
            "unchecked": list(new.unchecked),
            "detail": json.loads(new.detail.model_dump_json()),
        }
        for field in (*_ROW_FIELDS, "detail"):
            if getattr(old, field) != fresh[field]:
                diffs.append(f"scenario {old.position} {field} differs"[:300])
    return diffs


def _stored_ai_step(record: ReplayRecord, snapshot):
    """The strategist step fed with the recorded outputs only: the typed proposals are
    re-validated and re-evaluated by the engine; a missing output means the replay diverged."""
    from app.agents.budget import BudgetedLLM
    from app.platform import llm_sources as src
    from app.platform.ai_recover import VERSIONS, AiStep, StoredOutputsLLM, schema_of

    versions = {o.prompt_version for o in record.llm_outputs}
    if len(versions) != 1 or not versions <= set(VERSIONS):
        raise ReplayUnavailable(
            "PROMPT_VERSION_CHANGED", f"recorded with {sorted(versions)}, known {list(VERSIONS)}"
        )
    (version,) = versions
    stored = BudgetedLLM(StoredOutputsLLM(record.llm_outputs), max_calls=len(record.llm_outputs))
    llm = src.TrackedLLM(stored, src.RECORDED, schema_of(version), purpose="strategist")
    step = AiStep(llm, record.llm_outputs[0].model_id, version=version)
    step.bind(snapshot)
    return step.step
