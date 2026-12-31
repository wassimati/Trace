"""Analyses and their evaluated scenarios (ENG-05).

Creation (`create`) runs in **one** tenant transaction:

1. replay check: the same `idempotency_key` with the same request returns the existing
   analysis (HTTP 200); a different request is `409 IDEMPOTENCY_CONFLICT`. Keys are per
   tenant and are also the job's key (D-24), so a key already used by another job conflicts;
2. precondition: `snapshot_hash` is the tenant's active snapshot (else 409
   `SNAPSHOT_NOT_ACTIVE`); for kinds with an incident (`recover`, `robustness`) the incident
   exists (422 `UNKNOWN_INCIDENT`) and was reported on that snapshot (409
   `INCIDENT_SNAPSHOT_MISMATCH`); `n1_scan` has no incident;
3. the `analysis.<kind>` job and the analysis row are inserted together (quota: 429).

Either both rows exist or neither does. Results are written by the worker inside its fenced
success transaction (JobStore.succeed): `write_result` for recover scenarios,
`complete_report` for report kinds (the report itself is the job result), so a result appears
exactly when the job turns `succeeded`, and a worker that lost its lease writes nothing.

Report kinds (`n1_scan`, `robustness`) are read with `latest_report` and `report`.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from typing import Any, NamedTuple
from uuid import UUID

from sqlalchemy import Connection, Engine, text

from app.domain.results import ScenarioDetail
from app.domain.v2.analysis import ScenarioMetricsV2
from app.domain.v2.jobs import JobKind, JobRequest, JobView
from app.engine.recover_run import ScenarioRow
from app.jobs.store import _VIEW_COLUMNS, IdempotencyConflict, JobStore, _view
from app.platform.db import tenant_tx
from app.platform.errors import Conflict, TraceDomainError
from app.platform.ids import new_id
from app.platform.incident_store import (
    IncidentStore,
    NoActiveSnapshot,
    SnapshotNotActive,
    active_snapshot,
)

RESULT_SCHEMA = "analysis.recover/1"

JOB_KIND_OF = {
    "recover": JobKind.ANALYSIS_RECOVER,
    "n1_scan": JobKind.ANALYSIS_N1_SCAN,
    "robustness": JobKind.ANALYSIS_ROBUSTNESS,
    "safety_envelope": JobKind.ANALYSIS_SAFETY_ENVELOPE,
}
"""Analysis kind -> the job kind that computes it (one job per analysis)."""
NEEDS_INCIDENT = frozenset({"recover", "robustness", "safety_envelope"})
"""Kinds analysed for one stored incident; `n1_scan` scans the snapshot's own failures."""
REPORT_KINDS = frozenset({"n1_scan", "robustness", "safety_envelope"})
NEEDS_PLAN = frozenset({"safety_envelope"})
"""Kinds computed for one candidate plan of a succeeded `recover` analysis (D-89)."""
"""Kinds whose result is one typed report stored as the job result (no scenario rows)."""


def report_schema(kind: str) -> str:
    return f"analysis.{kind}/1"


class UnknownIncident(TraceDomainError):
    status, code = 422, "UNKNOWN_INCIDENT"


class UnknownPlan(TraceDomainError):
    status, code = 422, "UNKNOWN_PLAN"


class IncidentSnapshotMismatch(Conflict):
    code = "INCIDENT_SNAPSHOT_MISMATCH"


AI_ASSISTED = "ai_assisted"
"""Analysis mode (D-91): `recover` only; the job kind is analysis.recover_ai, the stored kind
stays `recover` so explanations, approval and replay treat both modes alike."""


@dataclass(frozen=True)
class NewAnalysis:
    kind: str
    incident_uuid: UUID | None
    snapshot_hash: str
    idempotency_key: str
    plan_analysis_id: UUID | None = None
    plan_id: str | None = None
    mode: str = "deterministic"

    def body(self) -> dict[str, Any]:
        body: dict[str, Any] = {
            "kind": self.kind,
            "incident_uuid": None if self.incident_uuid is None else str(self.incident_uuid),
            "snapshot_hash": self.snapshot_hash,
        }
        if self.plan_id is not None:  # absent for other kinds: their stored bodies are unchanged
            body["plan"] = {"analysis_id": str(self.plan_analysis_id), "plan_id": self.plan_id}
        if self.mode == AI_ASSISTED:  # absent for deterministic: stored bodies are unchanged
            body["mode"] = AI_ASSISTED
        return body


@dataclass(frozen=True)
class StoredScenario:
    scenario_id: str
    plan_id: str
    metrics: ScenarioMetricsV2
    feasible: bool
    source: str | None = None


@dataclass(frozen=True)
class AnalysisRecord:
    analysis_id: UUID
    kind: str
    job: JobView
    snapshot_hash: str
    scenarios: tuple[StoredScenario, ...] = ()
    recommended_plan_id: str | None = None
    mode: str = "deterministic"


@dataclass(frozen=True)
class AnalysisInputs:
    """What a worker reads about its analysis row (and its incident, if any)."""

    kind: str
    snapshot_hash: str
    incident: Any | None
    """IncidentRecord, or None for kinds without an incident (or a dangling id)."""
    incident_uuid: UUID | None


class StoredReport(NamedTuple):
    analysis_id: UUID
    report: dict[str, Any]
    """`VulnerabilityReport` / `RobustnessReport` as JSON (`model_validate` it to type it)."""


class AnalysisStore:
    def __init__(self, engine: Engine) -> None:
        self.engine = engine

    # ------------------------------------------------------------------ creation

    def create(
        self,
        tenant_id: UUID,
        request: NewAnalysis,
        *,
        max_simulations: int,
        created_by: UUID | None = None,
        max_active: int | None = None,
        max_attempts: int = 3,
    ) -> tuple[AnalysisRecord, bool]:
        """Returns (analysis, created). The API answers 501 for a report kind with no
        registered computation before calling this (app.jobs.analysis_reports)."""
        if request.kind not in JOB_KIND_OF:
            raise TraceDomainError(f"analysis kind {request.kind} is not handled by this store")
        if request.mode == AI_ASSISTED and request.kind != "recover":
            raise TraceDomainError("only a recover analysis has an AI-assisted mode")
        if (request.incident_uuid is None) == (request.kind in NEEDS_INCIDENT):
            raise TraceDomainError(f"incident_uuid does not match analysis kind {request.kind}")
        if (request.plan_id is None or request.plan_analysis_id is None) == (
            request.kind in NEEDS_PLAN
        ):
            raise TraceDomainError(f"plan does not match analysis kind {request.kind}")
        body = request.body()
        with tenant_tx(self.engine, tenant_id) as conn:
            conn.execute(
                text("SELECT pg_advisory_xact_lock(hashtextextended(:k, 11))"),
                {"k": f"{tenant_id}|analysis|{request.idempotency_key}"},
            )
            existing = conn.execute(
                text(
                    "SELECT id, request = CAST(:b AS jsonb) AS same FROM analyses"
                    " WHERE idempotency_key = :k"
                ),
                {"k": request.idempotency_key, "b": json.dumps(body)},
            ).first()
            if existing is not None:
                if not existing.same:
                    raise IdempotencyConflict(
                        "idempotency key already used for a different analysis",
                        idempotency_key=request.idempotency_key,
                    )
                view = self._view_in(conn, existing.id)
                assert view is not None
                return view, False

            active = active_snapshot(conn)
            if active is None:
                raise NoActiveSnapshot("the organization has no active snapshot")
            active_hash, snapshot = active
            if request.snapshot_hash != active_hash:
                raise SnapshotNotActive(
                    "analyses run on the active snapshot",
                    snapshot_hash=request.snapshot_hash,
                    active_snapshot_hash=active_hash,
                )
            if request.incident_uuid is not None:
                incident = IncidentStore.get_in(conn, request.incident_uuid)
                if incident is None:
                    raise UnknownIncident(
                        "incident not found", incident_uuid=str(request.incident_uuid)
                    )
                if incident.draft.snapshot_id != snapshot.snapshot_id:
                    raise IncidentSnapshotMismatch(
                        "the incident was reported on another snapshot",
                        incident_snapshot_id=incident.draft.snapshot_id,
                        snapshot_id=snapshot.snapshot_id,
                    )
            if request.plan_id is not None:
                self._check_plan(conn, request)

            analysis_id = new_id()
            payload: dict[str, Any] = {
                "analysis_id": str(analysis_id),
                "snapshot_hash": request.snapshot_hash,
                "max_simulations": max_simulations,
            }
            if request.incident_uuid is not None:
                payload["incident_uuid"] = str(request.incident_uuid)
            if request.plan_id is not None:
                payload["plan_analysis_id"] = str(request.plan_analysis_id)
                payload["plan_id"] = request.plan_id
            job, _ = JobStore(self.engine).enqueue_in(
                conn,
                tenant_id,
                JobRequest(
                    kind=JobKind.ANALYSIS_RECOVER_AI
                    if request.mode == AI_ASSISTED
                    else JOB_KIND_OF[request.kind],
                    idempotency_key=request.idempotency_key,
                    max_attempts=max_attempts,
                    payload=payload,
                ),
                max_active=max_active,
            )
            conn.execute(
                text(
                    "INSERT INTO analyses (tenant_id, id, kind, incident_id, snapshot_hash,"
                    " job_id, idempotency_key, request, created_by) VALUES (:t, :i, :k, :inc,"
                    " :h, :j, :key, CAST(:b AS jsonb), :u)"
                ),
                {
                    "t": tenant_id,
                    "i": analysis_id,
                    "k": request.kind,
                    "inc": request.incident_uuid,
                    "h": request.snapshot_hash,
                    "j": job.job_id,
                    "key": request.idempotency_key,
                    "b": json.dumps(body),
                    "u": created_by,
                },
            )
            return (
                AnalysisRecord(
                    analysis_id, request.kind, job, request.snapshot_hash, mode=request.mode
                ),
                True,
            )

    @staticmethod
    def _check_plan(conn: Connection, request: NewAnalysis) -> None:
        """The plan must be a scenario of a succeeded `recover` analysis of the same incident on
        the same snapshot (RLS: another tenant's analysis does not exist here)."""
        source = conn.execute(
            text(
                "SELECT a.kind, a.incident_id, a.snapshot_hash, j.status FROM analyses a"
                " JOIN jobs j ON j.id = a.job_id WHERE a.id = :a"
            ),
            {"a": request.plan_analysis_id},
        ).first()
        ref = {"analysis_id": str(request.plan_analysis_id), "plan_id": request.plan_id}
        if source is None or source.kind != "recover":
            raise UnknownPlan("plan.analysis_id is not a recover analysis", **ref)
        if source.status != "succeeded":
            raise UnknownPlan("the plan's analysis has not succeeded", **ref)
        if source.incident_id != request.incident_uuid:
            raise UnknownPlan("the plan's analysis is about another incident", **ref)
        if source.snapshot_hash != request.snapshot_hash:
            raise UnknownPlan("the plan's analysis ran on another snapshot", **ref)
        found = conn.execute(
            text("SELECT 1 FROM analysis_scenarios WHERE analysis_id = :a AND plan_id = :p"),
            {"a": request.plan_analysis_id, "p": request.plan_id},
        ).first()
        if found is None:
            raise UnknownPlan("the plan is not a scenario of that analysis", **ref)

    # ------------------------------------------------------------------ reads

    def get(self, tenant_id: UUID, analysis_id: UUID) -> AnalysisRecord | None:
        with tenant_tx(self.engine, tenant_id) as conn:
            return self._view_in(conn, analysis_id)

    @staticmethod
    def _view_in(conn: Connection, analysis_id: UUID) -> AnalysisRecord | None:
        cols = ", ".join(f"j.{c.strip()}" for c in _VIEW_COLUMNS.split(","))
        row = conn.execute(
            text(
                "SELECT a.kind AS analysis_kind, a.snapshot_hash, a.recommended_plan_id,"
                " COALESCE(a.request ->> 'mode', 'deterministic') AS analysis_mode,"
                f" {cols} FROM analyses a JOIN jobs j ON j.id = a.job_id WHERE a.id = :a"
            ),
            {"a": analysis_id},
        ).first()
        if row is None:
            return None
        scenarios = conn.execute(
            text(
                "SELECT scenario_id, plan_id, metrics, feasible, source FROM analysis_scenarios"
                " WHERE analysis_id = :a ORDER BY position"
            ),
            {"a": analysis_id},
        ).all()
        return AnalysisRecord(
            analysis_id=analysis_id,
            kind=row.analysis_kind,
            job=_view(row),
            snapshot_hash=row.snapshot_hash,
            scenarios=tuple(
                StoredScenario(
                    s.scenario_id,
                    s.plan_id,
                    ScenarioMetricsV2.model_validate(s.metrics),
                    s.feasible,
                    s.source,
                )
                for s in scenarios
            ),
            recommended_plan_id=row.recommended_plan_id,
            mode=row.analysis_mode,
        )

    def scenario(
        self, tenant_id: UUID, analysis_id: UUID, scenario_id: str
    ) -> ScenarioDetail | None:
        with tenant_tx(self.engine, tenant_id) as conn:
            detail = conn.execute(
                text(
                    "SELECT detail FROM analysis_scenarios"
                    " WHERE analysis_id = :a AND scenario_id = :s"
                ),
                {"a": analysis_id, "s": scenario_id},
            ).scalar_one_or_none()
        return None if detail is None else ScenarioDetail.model_validate(detail)

    def latest_report(self, tenant_id: UUID, kind: str, snapshot_hash: str) -> StoredReport | None:
        """The report of the newest **succeeded** analysis of `kind` on that snapshot (by
        completion time), or None. Queued, running, failed and cancelled analyses never
        count, and another tenant's analyses are invisible (RLS)."""
        if kind not in REPORT_KINDS:
            raise TraceDomainError(f"analysis kind {kind} has no report")
        with tenant_tx(self.engine, tenant_id) as conn:
            row = conn.execute(
                text(
                    "SELECT a.id, j.result FROM analyses a JOIN jobs j ON j.id = a.job_id"
                    " WHERE a.kind = :k AND a.snapshot_hash = :h AND j.status = 'succeeded'"
                    " AND a.completed_at IS NOT NULL AND a.result_schema = :s"
                    " ORDER BY a.completed_at DESC, a.created_at DESC, a.id DESC LIMIT 1"
                ),
                {"k": kind, "h": snapshot_hash, "s": report_schema(kind)},
            ).first()
        return None if row is None else StoredReport(row.id, row.result["report"])

    def report(self, tenant_id: UUID, analysis_id: UUID, kind: str) -> dict[str, Any] | None:
        """The stored report of that analysis, or None when there is no analysis of `kind`
        with that id for this tenant **or** it has not succeeded (yet): use `get` for the
        job status."""
        if kind not in REPORT_KINDS:
            raise TraceDomainError(f"analysis kind {kind} has no report")
        with tenant_tx(self.engine, tenant_id) as conn:
            row = conn.execute(
                text(
                    "SELECT j.result FROM analyses a JOIN jobs j ON j.id = a.job_id"
                    " WHERE a.id = :a AND a.kind = :k AND j.status = 'succeeded'"
                    " AND a.result_schema = :s"
                ),
                {"a": analysis_id, "k": kind, "s": report_schema(kind)},
            ).first()
        return None if row is None else row.result["report"]

    def inputs(self, tenant_id: UUID, analysis_id: UUID) -> AnalysisInputs | None:
        """The analysis row (kind, snapshot hash, incident) for the worker, or None."""
        with tenant_tx(self.engine, tenant_id) as conn:
            row = conn.execute(
                text("SELECT kind, snapshot_hash, incident_id FROM analyses WHERE id = :a"),
                {"a": analysis_id},
            ).first()
            if row is None:
                return None
            incident = None
            if row.incident_id is not None:
                incident = IncidentStore.get_in(conn, row.incident_id)
            return AnalysisInputs(row.kind, row.snapshot_hash, incident, row.incident_id)

    def incident_and_request(self, tenant_id: UUID, analysis_id: UUID):
        """(IncidentRecord | None, analysis exists) for the worker."""
        with tenant_tx(self.engine, tenant_id) as conn:
            incident_id = conn.execute(
                text("SELECT incident_id FROM analyses WHERE id = :a"), {"a": analysis_id}
            ).first()
            if incident_id is None:
                return None, False
            return IncidentStore.get_in(conn, incident_id[0]), True

    # ------------------------------------------------------------------ worker write

    @staticmethod
    def write_result(
        conn: Connection,
        analysis_id: UUID,
        rows: list[ScenarioRow],
        *,
        recommended_plan_id: str | None,
        engine_version: str,
    ) -> None:
        """Runs inside JobStore.succeed's fenced transaction (tenant context already set)."""
        AnalysisStore._complete(
            conn, analysis_id, RESULT_SCHEMA, engine_version, recommended_plan_id
        )
        for row in rows:
            conn.execute(
                text(
                    "INSERT INTO analysis_scenarios (tenant_id, analysis_id, scenario_id,"
                    " position, plan_id, source, feasible, rank, metrics, unchecked, detail)"
                    " VALUES (current_setting('app.tenant_id')::uuid, :a, :sid, :pos, :pid,"
                    " :src, :f, :rank, CAST(:m AS jsonb), CAST(:u AS jsonb), CAST(:d AS jsonb))"
                ),
                {
                    "a": analysis_id,
                    "sid": row.scenario_id,
                    "pos": row.position,
                    "pid": row.plan_id,
                    "src": row.source,
                    "f": row.feasible,
                    "rank": row.rank,
                    "m": row.metrics.model_dump_json(),
                    "u": json.dumps(list(row.unchecked)),
                    "d": row.detail.model_dump_json(),
                },
            )

    @staticmethod
    def complete_report(conn: Connection, analysis_id: UUID, kind: str, engine_version: str):
        """Marks a report analysis completed, inside JobStore.succeed's fenced transaction;
        the report itself is the job result written by the same transaction."""
        AnalysisStore._complete(conn, analysis_id, report_schema(kind), engine_version, None)

    @staticmethod
    def _complete(
        conn: Connection,
        analysis_id: UUID,
        schema: str,
        engine_version: str,
        recommended_plan_id: str | None,
    ) -> None:
        updated = conn.execute(
            text(
                "UPDATE analyses SET engine_version = :v, result_schema = :s,"
                " recommended_plan_id = :r, completed_at = now()"
                " WHERE id = :a AND completed_at IS NULL"
            ),
            {"v": engine_version, "s": schema, "r": recommended_plan_id, "a": analysis_id},
        ).rowcount
        if updated != 1:
            raise TraceDomainError("analysis missing or already completed")
