"""Decision approval (ENG-06): fresh-state validation, atomic append-only record.

An approval turns one **stored, evaluated** plan of a succeeded analysis into an `APPROVED`
`DecisionRecord`. The client names the plan; it never supplies actions, metrics or
feasibility. `expected_objective` is what the operator saw: it must equal a fresh
evaluation, so a decision is never taken on a figure the server cannot reproduce.

Phases (docs/architecture/decisions.md):

1. **Read** (short tenant transaction): idempotent replay; analysis, job, provenance, stored
   scenario, incident and snapshot.
2. **Evaluate** (no transaction, no lock): the stored plan is re-simulated on the immutable
   snapshot with the deployed engine and compared with the stored result; feasibility, the
   hard constraints the engine could not verify (fail closed), approval limit and site scope.
3. **Commit** (one tenant transaction under the tenant's exclusive operational-state lock):
   membership re-read (`FOR SHARE`), replay re-check, the snapshot is still active, the
   network records still compile to it, no other approved decision on that snapshot; then
   the decision row, its audit entry and its `decision.approved` outbox row commit together.

Phase 2 is valid at commit because its input is identified by content hash and phase 3
proves that hash is still the operational state while holding the lock that every network
write and activation must take.
"""

from __future__ import annotations

import base64
import json
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any
from uuid import UUID, uuid4

from sqlalchemy import Connection, Engine, text
from sqlalchemy.exc import IntegrityError

from app.domain.actions import RecoveryPlan
from app.domain.incident import VehicleBreakdownIncident, subject_id
from app.domain.v2.analysis import ScenarioMetricsV2
from app.domain.v2.common import Money
from app.domain.v2.decisions import DecisionApprovalRequest, DecisionRecord, DecisionStatus
from app.domain.v2.incident import IncidentDraft
from app.domain.v2.snapshot import WorldSnapshotV2
from app.domain.v2.tenancy import TenantContext
from app.engine.approval_policy import limitations, plan_reach, unverified_hard_constraints
from app.engine.snapshot_engine import SnapshotEngine
from app.engine.snapshot_port import IncidentNotSupported, engine_incident
from app.jobs.store import IdempotencyConflict
from app.platform.analysis_store import RESULT_SCHEMA
from app.platform.audit import append_audit, canonical, chain_hash
from app.platform.db import lock_operational_state, tenant_tx
from app.platform.errors import Conflict, Forbidden, NotFound, StaleSnapshot, TraceDomainError
from app.platform.ids import new_id
from app.platform.opstate import pending_changes

# --------------------------------------------------------------------------- errors


class AnalysisNotComplete(Conflict):
    code = "ANALYSIS_NOT_COMPLETE"


class MissingProvenance(Conflict):
    code = "MISSING_PROVENANCE"


class EngineVersionChanged(Conflict):
    code = "ENGINE_VERSION_CHANGED"


class EvaluationChanged(Conflict):
    code = "EVALUATION_CHANGED"


class ObjectiveMismatch(Conflict):
    code = "OBJECTIVE_MISMATCH"


class DecisionExists(Conflict):
    code = "DECISION_EXISTS"


class DecisionConflict(Conflict):
    code = "DECISION_CONFLICT"


class Unprocessable(TraceDomainError):
    status = 422

    def __init__(self, code: str, message: str, **details: Any) -> None:
        super().__init__(message, **details)
        self.code = code


class ApprovalForbidden(Forbidden):
    def __init__(self, code: str, message: str, **details: Any) -> None:
        super().__init__(message, **details)
        self.code = code


# --------------------------------------------------------------------------- records


_COLUMNS = (
    "id, tenant_id, sequence, status, analysis_id, plan_id, snapshot_hash, engine_version,"
    " objective_minor, currency, approved_by, approved_at, comment, previous_record_hash,"
    " record_hash, request"
)


def _record(row) -> DecisionRecord:
    return DecisionRecord(
        decision_id=row.id,
        tenant_id=row.tenant_id,
        analysis_id=row.analysis_id,
        plan_id=row.plan_id,
        snapshot_hash=row.snapshot_hash,
        engine_version=row.engine_version,
        objective=Money(amount_minor=row.objective_minor, currency=row.currency.strip()),
        status=row.status,
        approved_by=row.approved_by,
        approved_at=row.approved_at,
        comment=row.comment,
        sequence=row.sequence,
        previous_record_hash=row.previous_record_hash,
        record_hash=row.record_hash,
    )


def record_body(r: DecisionRecord) -> dict[str, Any]:
    """The hashed content of a record: every field except `record_hash`."""
    return r.model_dump(mode="json", exclude={"record_hash"})


@dataclass(frozen=True)
class Evaluated:
    scenario_id: str
    incident_id: UUID
    engine_version: str
    metrics: ScenarioMetricsV2
    plan: RecoveryPlan
    sites: tuple[str, ...]
    claims: list[str]
    evidence: dict[str, Any]


class DecisionStore:
    def __init__(self, engine: Engine) -> None:
        self.engine = engine

    # ------------------------------------------------------------------ approve

    def approve(
        self, tenant: TenantContext, request: DecisionApprovalRequest
    ) -> tuple[DecisionRecord, bool]:
        """Returns (record, created). Raises a typed error for every refusal."""
        body = request.model_dump(mode="json")
        with tenant_tx(self.engine, tenant.tenant_id) as conn:
            replay = self._replay(conn, tenant, request.idempotency_key, body)
            if replay is not None:
                return replay, False
            loaded = self._load(conn, request)
        evaluated = self._evaluate(tenant, request, *loaded)
        return self._commit(tenant, request, body, evaluated)

    @staticmethod
    def _replay(
        conn: Connection, tenant: TenantContext, key: str, body: dict
    ) -> DecisionRecord | None:
        """The first record for this key, if the same user sent the same body. Another
        user's key is a conflict, never a replay: nobody receives a decision they did not
        take (the audit names only the approver)."""
        row = conn.execute(
            text(
                f"SELECT {_COLUMNS}, request = CAST(:b AS jsonb) AS same FROM decisions"
                " WHERE idempotency_key = :k ORDER BY sequence LIMIT 1"
            ),
            {"k": key, "b": json.dumps(body)},
        ).first()
        if row is None:
            return None
        if not row.same or row.approved_by != tenant.user_id:
            raise IdempotencyConflict(
                "idempotency key already used for a different approval", idempotency_key=key
            )
        return _record(row)

    @staticmethod
    def _load(conn: Connection, request: DecisionApprovalRequest):
        analysis = conn.execute(
            text(
                "SELECT a.kind, a.snapshot_hash, a.incident_id, a.engine_version,"
                " a.result_schema, j.status, j.result FROM analyses a"
                " JOIN jobs j ON j.id = a.job_id WHERE a.id = :a"
            ),
            {"a": request.analysis_id},
        ).first()
        if analysis is None:
            raise NotFound("analysis not found")
        if analysis.kind != "recover" or analysis.incident_id is None:
            raise Unprocessable(
                "ANALYSIS_KIND_NOT_APPROVABLE",
                "only plans of a recover analysis can be approved",
                kind=analysis.kind,
            )
        if analysis.status != "succeeded":
            raise AnalysisNotComplete(
                "only plans of a succeeded analysis can be approved", job_status=analysis.status
            )
        provenance = (analysis.result or {}).get("provenance") or {}
        if (
            analysis.result_schema != RESULT_SCHEMA
            or not analysis.engine_version
            or provenance.get("origin") != "ENGINE"
            or provenance.get("snapshot_hash") != analysis.snapshot_hash
            or provenance.get("engine_version") != analysis.engine_version
        ):
            raise MissingProvenance("the analysis has no complete ENGINE provenance")
        scenario = conn.execute(
            text(
                "SELECT scenario_id, feasible, metrics, unchecked, detail"
                " FROM analysis_scenarios WHERE analysis_id = :a AND plan_id = :p"
            ),
            {"a": request.analysis_id, "p": request.plan_id},
        ).first()
        if scenario is None:
            raise NotFound("plan not found in this analysis", plan_id=request.plan_id)
        if request.base_snapshot_hash != analysis.snapshot_hash:
            raise StaleSnapshot(
                "the plan was evaluated on another snapshot",
                base_snapshot_hash=request.base_snapshot_hash,
                analysis_snapshot_hash=analysis.snapshot_hash,
            )
        active = conn.execute(text("SELECT content_hash FROM snapshots WHERE active")).first()
        if active is None or active.content_hash != analysis.snapshot_hash:
            raise StaleSnapshot(
                "the plan's snapshot is no longer the active snapshot; re-run the analysis",
                analysis_snapshot_hash=analysis.snapshot_hash,
                active_snapshot_hash=active.content_hash if active else None,
            )
        if not scenario.feasible:
            raise Unprocessable(
                "PLAN_INFEASIBLE", "the plan is infeasible", plan_id=request.plan_id
            )
        draft = conn.execute(
            text("SELECT draft FROM incidents WHERE id = :i"), {"i": analysis.incident_id}
        ).scalar_one()
        body = conn.execute(
            text("SELECT body FROM snapshots WHERE content_hash = :h"),
            {"h": analysis.snapshot_hash},
        ).scalar_one()
        return analysis, scenario, IncidentDraft.model_validate(draft), body

    def _evaluate(
        self, tenant: TenantContext, request, analysis, scenario, draft, body
    ) -> Evaluated:
        snapshot = WorldSnapshotV2.model_validate(body)
        engine = SnapshotEngine()
        prepared = engine.prepare(snapshot)
        if prepared.snapshot_hash != analysis.snapshot_hash:
            raise MissingProvenance("stored snapshot does not match its hash")
        try:
            incident = engine_incident(draft, analysis.incident_id, snapshot)
        except IncidentNotSupported as exc:
            raise Unprocessable(exc.code, str(exc)) from None
        plan = RecoveryPlan.model_validate(scenario.detail["plan"])
        fresh = engine.evaluate(prepared, incident, plan)
        if fresh.detail is None:
            raise Unprocessable("RESULT_CONTRACT_LIMIT", fresh.detail_omitted or "no detail")
        if fresh.provenance.engine_version != analysis.engine_version:
            raise EngineVersionChanged(
                "the engine changed since the analysis; re-run it",
                analysis_engine_version=analysis.engine_version,
                engine_version=fresh.provenance.engine_version,
            )
        stored = ScenarioMetricsV2.model_validate(scenario.metrics)
        if fresh.metrics != stored or fresh.feasible != scenario.feasible:
            raise EvaluationChanged(
                "the fresh evaluation differs from the stored analysis result",
                stored=stored.model_dump(mode="json"),
                fresh=fresh.metrics.model_dump(mode="json"),
            )
        if not fresh.feasible:
            raise Unprocessable("PLAN_INFEASIBLE", "the plan is infeasible")
        if fresh.metrics.objective != request.expected_objective:
            raise ObjectiveMismatch(
                "the evaluated objective differs from the one shown to you",
                expected=request.expected_objective.model_dump(mode="json"),
                evaluated=fresh.metrics.objective.model_dump(mode="json"),
            )
        unverified = unverified_hard_constraints(snapshot, fresh.unchecked)
        if unverified:
            raise Unprocessable(
                "UNVERIFIED_CONSTRAINTS",
                "the plan cannot be approved: applicable hard constraints were not verified",
                constraints=unverified,
            )
        reach = plan_reach(snapshot, incident, plan)
        sites = tuple(sorted(reach.sites))
        _authorize(tenant, fresh.metrics.objective, sites)
        evidence = {
            "scenario_id": scenario.scenario_id,
            "result_schema": analysis.result_schema,
            "provenance": fresh.provenance.model_dump(mode="json"),
            "fresh_metrics": fresh.metrics.model_dump(mode="json"),
            "matches_stored_result": True,
            "feasible": True,
            "hard_violations": 0,
            "unverified_hard_constraints": [],
            "informational_limitations": [
                {"code": x.code, "detail": x.text} for x in limitations(snapshot) if not x.hard
            ],
            "touched_sites": list(sites),
            "claims": reach.claims(),
            "incident": (
                {"vehicle_id": incident.target_vehicle_id, "at_min": incident.at}
                if isinstance(incident, VehicleBreakdownIncident)  # unchanged shape (ENG-06)
                else {
                    "kind": incident.type,
                    "subject_id": subject_id(incident),
                    "at_min": incident.at,
                }
            ),
        }
        return Evaluated(
            scenario.scenario_id,
            analysis.incident_id,
            analysis.engine_version,
            fresh.metrics,
            plan,
            sites,
            reach.claims(),
            evidence,
        )

    def _commit(
        self, tenant: TenantContext, request, body: dict, ev: Evaluated
    ) -> tuple[DecisionRecord, bool]:
        tid = tenant.tenant_id
        try:
            with tenant_tx(self.engine, tid) as conn:
                lock_operational_state(conn, tid, exclusive=True)
                replay = self._replay(conn, tenant, request.idempotency_key, body)
                if replay is not None:
                    return replay, False
                _authorize(_reload_member(conn, tenant), ev.metrics.objective, ev.sites)
                active = conn.execute(
                    text("SELECT content_hash, body, created_at FROM snapshots WHERE active")
                ).first()
                if active is None or active.content_hash != request.base_snapshot_hash:
                    raise StaleSnapshot(
                        "the active snapshot changed during approval; re-run the analysis",
                        active_snapshot_hash=active.content_hash if active else None,
                    )
                changes = pending_changes(conn, tid, active.body, active.created_at)
                if changes:
                    # a site-scoped approver sees how many records changed, not which
                    details = (
                        {"changed": changes}
                        if tenant.site_ids is None
                        else {"changed_count": len(changes)}
                    )
                    raise StaleSnapshot(
                        "network records changed since the active snapshot was compiled;"
                        " compile and activate a new snapshot, then re-run the analysis",
                        **details,
                    )
                existing = conn.execute(
                    text(
                        "SELECT id FROM decisions WHERE snapshot_hash = :h AND status = 'APPROVED'"
                    ),
                    {"h": request.base_snapshot_hash},
                ).first()
                if existing is not None:
                    raise DecisionExists(
                        "a plan was already approved on this snapshot",
                        decision_id=str(existing.id),
                    )
                _no_overlap(conn, ev.claims)
                record = self._insert(conn, tenant, request, body, ev)
                return record, True
        except IntegrityError as exc:  # backstops of the checks above (should not happen)
            constraint = getattr(getattr(exc.orig, "diag", None), "constraint_name", "") or ""
            if "idempotency_key" in constraint:
                with tenant_tx(self.engine, tid) as conn:
                    replay = self._replay(conn, request.idempotency_key, body)
                if replay is not None:
                    return replay, False
            if constraint == "decisions_one_approved_per_snapshot":
                raise DecisionExists("a plan was already approved on this snapshot") from None
            raise

    @staticmethod
    def _insert(conn, tenant: TenantContext, request, body, ev: Evaluated) -> DecisionRecord:
        last = conn.execute(
            text("SELECT sequence, record_hash FROM decisions ORDER BY sequence DESC LIMIT 1")
        ).first()
        sequence = 1 if last is None else last.sequence + 1
        previous = None if last is None else last.record_hash
        draft = DecisionRecord(
            decision_id=new_id(),
            tenant_id=tenant.tenant_id,
            analysis_id=request.analysis_id,
            plan_id=request.plan_id,
            snapshot_hash=request.base_snapshot_hash,
            engine_version=ev.engine_version,
            objective=ev.metrics.objective,
            status=DecisionStatus.APPROVED,
            approved_by=tenant.user_id,
            approved_at=datetime.now(UTC),
            comment=request.comment,
            sequence=sequence,
            previous_record_hash=previous,
            record_hash="pending",
        )
        record = draft.model_copy(update={"record_hash": chain_hash(previous, record_body(draft))})
        conn.execute(
            text(
                "INSERT INTO decisions (tenant_id, id, sequence, status, analysis_id, scenario_id,"
                " plan_id, incident_id, snapshot_hash, engine_version, result_schema,"
                " objective_minor, currency, approved_by, approved_at, comment, idempotency_key,"
                " request, plan, evidence, claims, correlation_id, previous_record_hash,"
                " record_hash) VALUES (:t, :id, :seq, :st, :a, :sc, :p, :inc, :h, :ev, :rs,"
                " :obj, :cur, :by, :at, :c, :key, CAST(:req AS jsonb), CAST(:plan AS jsonb),"
                " CAST(:evid AS jsonb), :claims, :cid, :prev, :hash)"
            ),
            {
                "t": tenant.tenant_id,
                "id": record.decision_id,
                "seq": record.sequence,
                "st": record.status.value,
                "a": record.analysis_id,
                "sc": ev.scenario_id,
                "p": record.plan_id,
                "inc": ev.incident_id,
                "h": record.snapshot_hash,
                "ev": record.engine_version,
                "rs": ev.evidence["result_schema"],
                "obj": record.objective.amount_minor,
                "cur": record.objective.currency,
                "by": record.approved_by,
                "at": record.approved_at,
                "c": record.comment,
                "key": request.idempotency_key,
                "req": json.dumps(body),
                "plan": ev.plan.model_dump_json(),
                "evid": canonical(ev.evidence),
                "claims": ev.claims,
                "cid": tenant.correlation_id,
                "prev": previous,
                "hash": record.record_hash,
            },
        )
        append_audit(
            conn,
            tenant.tenant_id,
            actor=f"user:{tenant.user_id}",
            action="decision.approved",
            subject=f"decision:{record.decision_id}",
            at=record.approved_at,
            data={
                "analysis_id": str(record.analysis_id),
                "plan_id": record.plan_id,
                "snapshot_hash": record.snapshot_hash,
                "objective_minor": record.objective.amount_minor,
                "currency": record.objective.currency,
                "sequence": record.sequence,
                "record_hash": record.record_hash,
                "correlation_id": tenant.correlation_id,
            },
        )
        conn.execute(
            text(
                "INSERT INTO outbox (tenant_id, topic, payload)"
                " VALUES (:t, 'decision.approved', CAST(:p AS jsonb))"
            ),
            {
                "t": tenant.tenant_id,
                "p": canonical(
                    {
                        "event_id": str(uuid4()),
                        "tenant_id": str(tenant.tenant_id),
                        "correlation_id": tenant.correlation_id,
                        "occurred_at": record.approved_at.isoformat(),
                        "decision_id": str(record.decision_id),
                        "analysis_id": str(record.analysis_id),
                        "plan_id": record.plan_id,
                        "snapshot_hash": record.snapshot_hash,
                        "sequence": record.sequence,
                    }
                ),
            },
        )
        return record

    # ------------------------------------------------------------------ reads

    def list(
        self, tenant_id: UUID, *, cursor: str | None = None, limit: int = 50
    ) -> tuple[list[DecisionRecord], str | None]:
        """Newest first (by chain sequence). Opaque cursor."""
        before = _decode(cursor) if cursor else None
        limit = max(1, min(limit, 200))
        with tenant_tx(self.engine, tenant_id) as conn:
            rows = conn.execute(
                text(
                    f"SELECT {_COLUMNS} FROM decisions WHERE CAST(:b AS integer) IS NULL"
                    " OR sequence < :b ORDER BY sequence DESC LIMIT :n"
                ),
                {"b": before, "n": limit + 1},
            ).all()
        page = [_record(r) for r in rows[:limit]]
        more = len(rows) > limit
        return page, _encode(page[-1].sequence) if more else None

    def verify_chain(self, tenant_id: UUID) -> int | None:
        """Recomputes the tenant's decision chain; the first broken sequence, or None."""
        previous = None
        with tenant_tx(self.engine, tenant_id) as conn:
            rows = conn.execute(text(f"SELECT {_COLUMNS} FROM decisions ORDER BY sequence")).all()
        for n, row in enumerate(rows, start=1):
            record = _record(row)
            if (
                record.sequence != n
                or record.previous_record_hash != previous
                or record.record_hash != chain_hash(previous, record_body(record))
            ):
                return record.sequence
            previous = record.record_hash
        return None


# --------------------------------------------------------------------------- helpers


def _authorize(tenant: TenantContext, cost: Money, sites: tuple[str, ...]) -> None:
    if not tenant.has("decision:approve"):
        raise ApprovalForbidden("FORBIDDEN", "missing permission", permission="decision:approve")
    if not tenant.may_approve(cost):
        raise ApprovalForbidden(
            "APPROVAL_LIMIT_EXCEEDED",
            "the plan's evaluated objective exceeds your approval limit",
            objective=cost.model_dump(mode="json"),
            approval_limit=tenant.approval_limit.model_dump(mode="json")
            if tenant.approval_limit
            else None,
        )
    outside = [s for s in sites if not tenant.covers_site(s)]
    if outside:
        raise ApprovalForbidden(
            "OUTSIDE_SITE_SCOPE", "the plan touches sites outside your scope", sites=outside
        )


def _no_overlap(conn: Connection, claims: list[str]) -> None:
    """D-39: approving does not change operational state, so an approved decision keeps
    its claim on every resource its plan reaches (vehicles, drivers, legs, shipments) until
    a later row invalidates it. A plan reaching any claimed resource was never evaluated
    together with that decision and is refused, on any snapshot."""
    rows = conn.execute(
        text(
            "SELECT d.id, d.claims FROM decisions d"
            " WHERE d.status = 'APPROVED' AND d.claims && CAST(:c AS text[])"
            " AND NOT EXISTS (SELECT 1 FROM decisions x"
            " WHERE x.id = d.id AND x.status = 'INVALIDATED') ORDER BY d.sequence"
        ),
        {"c": claims},
    ).all()
    if rows:
        raise DecisionConflict(
            "an approved decision already claims resources this plan reaches",
            decision_ids=[str(r.id) for r in rows],
            resources=sorted({c for r in rows for c in r.claims} & set(claims)),
        )


def _reload_member(conn: Connection, tenant: TenantContext) -> TenantContext:
    """The membership as committed now, locked against concurrent changes until commit."""
    row = conn.execute(
        text(
            "SELECT permissions, site_ids, approval_limit_minor, currency FROM memberships"
            " WHERE id = :m AND user_id = :u FOR SHARE"
        ),
        {"m": tenant.membership_id, "u": tenant.user_id},
    ).first()
    if row is None:
        raise ApprovalForbidden("FORBIDDEN", "membership no longer exists")
    return tenant.model_copy(
        update={
            "permissions": frozenset(row.permissions),
            "site_ids": frozenset(row.site_ids) if row.site_ids is not None else None,
            "approval_limit": None
            if row.approval_limit_minor is None
            else Money(amount_minor=row.approval_limit_minor, currency=row.currency.strip()),
        }
    )


def _encode(sequence: int) -> str:
    return base64.urlsafe_b64encode(f"seq|{sequence}".encode()).decode()


def _decode(cursor: str) -> int:
    from app.platform.snapshot_store import InvalidCursor

    try:
        tag, value = base64.urlsafe_b64decode(cursor.encode()).decode().split("|")
        if tag != "seq":
            raise ValueError
        return int(value)
    except (ValueError, UnicodeDecodeError):
        raise InvalidCursor("invalid cursor") from None
