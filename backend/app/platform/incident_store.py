"""Reported incidents (ENG-05 slice of ENG-04: storage + typed create/list).

An incident is an `IncidentDraft` pinned to the snapshot it was observed on. At creation it
must name the tenant's **active** snapshot and be something the engine can analyse
(`engine_incident`): today `VEHICLE_BREAKDOWN` on a vehicle of that snapshot, within its
horizon and within minute 2880. Every other kind is refused with 422
`INCIDENT_KIND_NOT_SUPPORTED` until ENG-04 models it; nothing is stored that could not be
analysed.

Idempotency (`Idempotency-Key` header, optional): the same key with the same draft returns the
stored incident; with a different draft it is `409 IDEMPOTENCY_CONFLICT`. Keys are per tenant.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import datetime
from uuid import UUID

from sqlalchemy import Connection, Engine, text

from app.domain.v2.incident import IncidentDraft
from app.domain.v2.snapshot import WorldSnapshotV2
from app.engine.snapshot_port import IncidentNotSupported, engine_incident
from app.jobs.store import IdempotencyConflict
from app.platform.db import tenant_tx
from app.platform.errors import Conflict, TraceDomainError
from app.platform.ids import new_id
from app.platform.snapshot_store import decode_cursor, encode_cursor


class NoActiveSnapshot(Conflict):
    code = "NO_ACTIVE_SNAPSHOT"


class SnapshotNotActive(Conflict):
    code = "SNAPSHOT_NOT_ACTIVE"


class IncidentRejected(TraceDomainError):
    """422 with a specific code (kind not modelled, unknown subject, time outside range)."""

    status = 422

    def __init__(self, code: str, message: str, **details) -> None:
        super().__init__(message, **details)
        self.code = code


@dataclass(frozen=True)
class IncidentRecord:
    incident_uuid: UUID
    draft: IncidentDraft
    created_at: datetime


_COLUMNS = "id, draft, created_at"


def _record(row) -> IncidentRecord:
    return IncidentRecord(row.id, IncidentDraft.model_validate(row.draft), row.created_at)


def active_snapshot(conn: Connection) -> tuple[str, WorldSnapshotV2] | None:
    """(content_hash, snapshot) of the active snapshot inside the caller's tenant_tx."""
    row = conn.execute(text("SELECT content_hash, body FROM snapshots WHERE active")).first()
    if row is None:
        return None
    return row.content_hash, WorldSnapshotV2.model_validate(row.body)


class IncidentStore:
    def __init__(self, engine: Engine) -> None:
        self.engine = engine

    def create(
        self,
        tenant_id: UUID,
        draft: IncidentDraft,
        *,
        idempotency_key: str | None = None,
        created_by: UUID | None = None,
    ) -> tuple[IncidentRecord, bool]:
        """Returns (incident, created). See the module docstring for the rules."""
        body = draft.model_dump(mode="json")
        with tenant_tx(self.engine, tenant_id) as conn:
            if idempotency_key is not None:
                # one writer per (tenant, key): a concurrent replay waits and then reads it
                conn.execute(
                    text("SELECT pg_advisory_xact_lock(hashtextextended(:k, 11))"),
                    {"k": f"{tenant_id}|incident|{idempotency_key}"},
                )
                existing = self._by_key(conn, idempotency_key, body)
                if existing is not None:
                    return existing, False
            active = active_snapshot(conn)
            if active is None:
                raise NoActiveSnapshot("the organization has no active snapshot")
            _, snapshot = active
            if draft.snapshot_id != snapshot.snapshot_id:
                raise SnapshotNotActive(
                    "incidents are reported on the active snapshot",
                    snapshot_id=draft.snapshot_id,
                    active_snapshot_id=snapshot.snapshot_id,
                )
            incident_uuid = new_id()
            try:
                engine_incident(draft, incident_uuid, snapshot)
            except IncidentNotSupported as exc:
                raise IncidentRejected(exc.code, str(exc)) from None
            row = conn.execute(
                text(
                    "INSERT INTO incidents (tenant_id, id, kind, snapshot_id, draft,"
                    " idempotency_key, created_by) VALUES (:t, :i, :k, :s, CAST(:d AS jsonb),"
                    f" :key, :u) RETURNING {_COLUMNS}"
                ),
                {
                    "t": tenant_id,
                    "i": incident_uuid,
                    "k": draft.kind.value,
                    "s": draft.snapshot_id,
                    "d": json.dumps(body),
                    "key": idempotency_key,
                    "u": created_by,
                },
            ).one()
            return _record(row), True

    @staticmethod
    def _by_key(conn: Connection, key: str, body: dict) -> IncidentRecord | None:
        row = conn.execute(
            text(
                f"SELECT {_COLUMNS}, draft = CAST(:d AS jsonb) AS same"
                " FROM incidents WHERE idempotency_key = :k"
            ),
            {"k": key, "d": json.dumps(body)},
        ).first()
        if row is None:
            return None
        if not row.same:
            raise IdempotencyConflict(
                "idempotency key already used for a different incident", idempotency_key=key
            )
        return _record(row)

    def get(self, tenant_id: UUID, incident_uuid: UUID) -> IncidentRecord | None:
        with tenant_tx(self.engine, tenant_id) as conn:
            return self.get_in(conn, incident_uuid)

    @staticmethod
    def get_in(conn: Connection, incident_uuid: UUID) -> IncidentRecord | None:
        row = conn.execute(
            text(f"SELECT {_COLUMNS} FROM incidents WHERE id = :i"), {"i": incident_uuid}
        ).first()
        return _record(row) if row else None

    def list(
        self, tenant_id: UUID, *, cursor: str | None = None, limit: int = 50
    ) -> tuple[list[IncidentRecord], str | None]:
        """Newest first; opaque cursor like the snapshot list."""
        after = decode_cursor(cursor) if cursor else None
        limit = max(1, min(limit, 200))
        with tenant_tx(self.engine, tenant_id) as conn:
            rows = conn.execute(
                text(
                    f"SELECT {_COLUMNS} FROM incidents"
                    " WHERE CAST(:t AS timestamptz) IS NULL"
                    " OR (created_at, id) < (CAST(:t AS timestamptz), CAST(:i AS uuid))"
                    " ORDER BY created_at DESC, id DESC LIMIT :n"
                ),
                {
                    "t": after[0] if after else None,
                    "i": after[1] if after else None,
                    "n": limit + 1,
                },
            ).all()
        page = [_record(r) for r in rows[:limit]]
        more = len(rows) > limit
        return page, encode_cursor(page[-1].created_at, page[-1].incident_uuid) if more else None
