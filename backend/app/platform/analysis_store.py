"""Analyses and their evaluated scenarios (ENG-05).

Creation (`create`) runs in **one** tenant transaction:

1. replay check: the same `idempotency_key` with the same request returns the existing
   analysis (HTTP 200); a different request is `409 IDEMPOTENCY_CONFLICT`. Keys are per
   tenant and are also the job's key (D-24), so a key already used by another job conflicts;
2. precondition: `snapshot_hash` is the tenant's active snapshot (else 409
   `SNAPSHOT_NOT_ACTIVE`), the incident exists (422 `UNKNOWN_INCIDENT`) and was reported on
   that snapshot (409 `INCIDENT_SNAPSHOT_MISMATCH`);
3. the `analysis.recover` job and the analysis row are inserted together (quota: 429).

Either both rows exist or neither does. Results are written by the worker with
`write_result` inside its fenced success transaction (JobStore.succeed), so scenarios appear
exactly when the job turns `succeeded`, and a worker that lost its lease writes nothing.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from typing import Any
from uuid import UUID

from sqlalchemy import Connection, Engine, text

from app.domain.results import ScenarioDetail
from app.domain.v2.analysis import ScenarioMetricsV2
from app.domain.v2.jobs import JobKind, JobRequest, JobView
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


class UnknownIncident(TraceDomainError):
    status, code = 422, "UNKNOWN_INCIDENT"


class IncidentSnapshotMismatch(Conflict):
    code = "INCIDENT_SNAPSHOT_MISMATCH"


@dataclass(frozen=True)
class ScenarioRow:
    scenario_id: str
    position: int
    plan_id: str
    source: str
    feasible: bool
    rank: int | None
    metrics: ScenarioMetricsV2
    unchecked: tuple[str, ...]
    detail: ScenarioDetail


@dataclass(frozen=True)
class NewAnalysis:
    kind: str
    incident_uuid: UUID
    snapshot_hash: str
    idempotency_key: str

    def body(self) -> dict[str, Any]:
        return {
            "kind": self.kind,
            "incident_uuid": str(self.incident_uuid),
            "snapshot_hash": self.snapshot_hash,
        }


@dataclass(frozen=True)
class StoredScenario:
    scenario_id: str
    plan_id: str
    metrics: ScenarioMetricsV2
    feasible: bool


@dataclass(frozen=True)
class AnalysisRecord:
    analysis_id: UUID
    kind: str
    job: JobView
    snapshot_hash: str
    scenarios: tuple[StoredScenario, ...] = ()
    recommended_plan_id: str | None = None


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
        """Returns (analysis, created). Only `kind = recover` reaches here (the API answers
        501 for the others)."""
        if request.kind != "recover":
            raise TraceDomainError(f"analysis kind {request.kind} is not handled by this store")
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

            analysis_id = new_id()
            job, _ = JobStore(self.engine).enqueue_in(
                conn,
                tenant_id,
                JobRequest(
                    kind=JobKind.ANALYSIS_RECOVER,
                    idempotency_key=request.idempotency_key,
                    max_attempts=max_attempts,
                    payload={
                        "analysis_id": str(analysis_id),
                        "incident_uuid": str(request.incident_uuid),
                        "snapshot_hash": request.snapshot_hash,
                        "max_simulations": max_simulations,
                    },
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
                AnalysisRecord(analysis_id, request.kind, job, request.snapshot_hash),
                True,
            )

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
                f" {cols} FROM analyses a JOIN jobs j ON j.id = a.job_id WHERE a.id = :a"
            ),
            {"a": analysis_id},
        ).first()
        if row is None:
            return None
        scenarios = conn.execute(
            text(
                "SELECT scenario_id, plan_id, metrics, feasible FROM analysis_scenarios"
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
                )
                for s in scenarios
            ),
            recommended_plan_id=row.recommended_plan_id,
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
        updated = conn.execute(
            text(
                "UPDATE analyses SET engine_version = :v, result_schema = :s,"
                " recommended_plan_id = :r, completed_at = now()"
                " WHERE id = :a AND completed_at IS NULL"
            ),
            {"v": engine_version, "s": RESULT_SCHEMA, "r": recommended_plan_id, "a": analysis_id},
        ).rowcount
        if updated != 1:
            raise TraceDomainError("analysis missing or already completed")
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
