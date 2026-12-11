"""The engine context of one stored recover analysis, for the AI and explanation endpoints
(AI-10 why-not / attribution, AI-11 my-plan, AI-14 copilot).

Loads, inside the tenant's transaction (RLS), the analysis, its stored scenarios, its incident and
its immutable snapshot; prepares the snapshot with the same `SnapshotEngine` the worker used and
exposes the same `SnapshotEnginePort`. Nothing is trusted from storage alone: every plan handed to
an explanation is evaluated again, and the fresh result must equal the stored one (metrics,
feasibility, engine version), exactly as decision approval does (ENG-06). If it does not, the
endpoints answer 409 instead of explaining a result the engine no longer produces.

The explanation functions (Soultane's `app.recovery`) take a v1 `World`: they get the lossless
v1 view of the same snapshot (`snapshot_to_world`), used for names and ids only; every evaluation
runs through the port on the prepared v2 snapshot.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from uuid import UUID

from sqlalchemy import text
from sqlalchemy.engine import Engine

from app.domain.actions import RecoveryPlan
from app.domain.incident import Incident
from app.domain.v2.adapter import snapshot_to_world
from app.domain.v2.analysis import Provenance, ScenarioMetricsV2
from app.domain.v2.incident import IncidentDraft
from app.domain.v2.snapshot import WorldSnapshotV2
from app.domain.world import World
from app.engine.snapshot_engine import PreparedSnapshot, SnapshotEngine
from app.engine.snapshot_port import IncidentNotSupported, SnapshotEnginePort, engine_incident
from app.platform.analysis_store import RESULT_SCHEMA
from app.platform.db import tenant_tx
from app.platform.decision_store import (
    AnalysisNotComplete,
    EngineVersionChanged,
    EvaluationChanged,
    MissingProvenance,
    Unprocessable,
)
from app.platform.errors import NotFound
from app.recovery.scoring import Evaluated, make_plan


@dataclass(frozen=True)
class StoredPlan:
    scenario_id: str
    state_hash: str
    plan: RecoveryPlan
    feasible: bool
    metrics: ScenarioMetricsV2


@dataclass
class AnalysisContext:
    analysis_id: UUID
    snapshot: WorldSnapshotV2
    prepared: PreparedSnapshot
    world: World
    """v1 view of the snapshot (names and ids for the explanation functions)."""
    incident: Incident
    port: SnapshotEnginePort
    engine_version: str
    recommended_plan_id: str | None
    plans: dict[str, StoredPlan]
    _checked: dict[str, Evaluated] = field(default_factory=dict)

    @property
    def snapshot_hash(self) -> str:
        return self.prepared.snapshot_hash

    def provenance(self) -> Provenance:
        return Provenance(
            origin="ENGINE", snapshot_hash=self.snapshot_hash, engine_version=self.engine_version
        )

    def evaluated(self, plan_id: str) -> Evaluated:
        """The stored plan, evaluated again; the fresh result must equal the stored one."""
        if plan_id in self._checked:
            return self._checked[plan_id]
        stored = self.plans.get(plan_id)
        if stored is None:
            raise NotFound("plan not found in this analysis", plan_id=plan_id[:64])
        # The stored scenario is the engine's evaluation of the plan as the strategy evaluated it:
        # search evaluates a plan before giving it its rationale, and the scenario id and state
        # hash cover the whole plan. Accept a re-evaluation only if it reproduces the stored
        # scenario exactly (id, state hash, v2 metrics, feasibility, engine version).
        forms = (stored.plan, make_plan(stored.plan.source, stored.plan.actions))
        result = None
        for form in forms:
            if form.id != stored.plan.id:
                continue
            candidate = self.port.evaluate(self.world, self.incident, form)
            fresh = self.port.evaluations[form.id]
            if fresh.provenance.engine_version != self.engine_version:
                raise EngineVersionChanged(
                    "the engine changed since the analysis; re-run it",
                    analysis_engine_version=self.engine_version,
                    engine_version=fresh.provenance.engine_version,
                )
            if (
                candidate.scenario_id == stored.scenario_id
                and candidate.state_hash == stored.state_hash
                and fresh.metrics == stored.metrics
                and fresh.feasible == stored.feasible
            ):
                result = candidate
                break
        if result is None:
            raise EvaluationChanged(
                "the fresh evaluation differs from the stored analysis result", plan_id=plan_id
            )
        item = Evaluated(stored.plan, result)
        self._checked[plan_id] = item
        return item

    def candidates(self) -> list[Evaluated]:
        """Every stored plan of the analysis, each checked as in `evaluated`."""
        return [self.evaluated(p) for p in self.plans]

    def recommended(self) -> Evaluated:
        if self.recommended_plan_id is None:
            raise Unprocessable(
                "NO_RECOMMENDATION", "the analysis found no feasible plan to compare with"
            )
        return self.evaluated(self.recommended_plan_id)


def load_context(engine: Engine, tenant_id: UUID, analysis_id: UUID) -> AnalysisContext:
    """404 for an unknown analysis (or another tenant's), 409 until it has succeeded, 422 for a
    report analysis (n1_scan, robustness: no plans to explain)."""
    with tenant_tx(engine, tenant_id) as conn:
        row = conn.execute(
            text(
                "SELECT a.kind, a.snapshot_hash, a.incident_id, a.engine_version,"
                " a.result_schema, a.recommended_plan_id, j.status, j.result"
                " FROM analyses a JOIN jobs j ON j.id = a.job_id WHERE a.id = :a"
            ),
            {"a": analysis_id},
        ).first()
        if row is None:
            raise NotFound("analysis not found")
        if row.kind != "recover" or row.incident_id is None:
            raise Unprocessable(
                "ANALYSIS_KIND_NOT_EXPLAINABLE",
                "only a recover analysis has plans to explain",
                kind=row.kind,
            )
        if row.status != "succeeded":
            raise AnalysisNotComplete("the analysis has not succeeded yet", job_status=row.status)
        provenance = (row.result or {}).get("provenance") or {}
        if (
            row.result_schema != RESULT_SCHEMA
            or not row.engine_version
            or provenance.get("origin") != "ENGINE"
            or provenance.get("snapshot_hash") != row.snapshot_hash
        ):
            raise MissingProvenance("the analysis has no complete ENGINE provenance")
        scenarios = conn.execute(
            text(
                "SELECT scenario_id, plan_id, feasible, metrics, detail -> 'plan' AS plan,"
                " detail -> 'result' ->> 'state_hash' AS state_hash"
                " FROM analysis_scenarios WHERE analysis_id = :a ORDER BY position"
            ),
            {"a": analysis_id},
        ).all()
        draft = conn.execute(
            text("SELECT draft FROM incidents WHERE id = :i"), {"i": row.incident_id}
        ).scalar_one()
        body = conn.execute(
            text("SELECT body FROM snapshots WHERE content_hash = :h"), {"h": row.snapshot_hash}
        ).scalar_one()

    snapshot = WorldSnapshotV2.model_validate(body)
    snapshot_engine = SnapshotEngine()
    prepared = snapshot_engine.prepare(snapshot)
    if prepared.snapshot_hash != row.snapshot_hash:
        raise MissingProvenance("stored snapshot does not match its hash")
    try:
        incident = engine_incident(IncidentDraft.model_validate(draft), row.incident_id, snapshot)
    except IncidentNotSupported as exc:
        raise Unprocessable(exc.code, str(exc)) from None
    return AnalysisContext(
        analysis_id=analysis_id,
        snapshot=snapshot,
        prepared=prepared,
        world=snapshot_to_world(snapshot).world,
        incident=incident,
        port=SnapshotEnginePort(snapshot_engine, prepared),
        engine_version=row.engine_version,
        recommended_plan_id=row.recommended_plan_id,
        plans={
            s.plan_id: StoredPlan(
                s.scenario_id,
                s.state_hash,
                RecoveryPlan.model_validate(s.plan),
                s.feasible,
                ScenarioMetricsV2.model_validate(s.metrics),
            )
            for s in scenarios
        },
    )
