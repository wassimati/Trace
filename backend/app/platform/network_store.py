"""Network records repository (PLT-02). Persistence only: the CRUD API is TEN-04 (Aya 1).

One row per record of a tenant's operational network. `data` is the WorldSnapshotV2 item of
its kind (Site, Lane, VehicleV2, DriverV2, LegV2, ShipmentV2) and is validated against that
model before every write, so the snapshot compiler can trust its shape. Cross-record checks
(references, capacity, routes) are not enforced on write: records are edited one at a time and
are temporarily inconsistent while a user works. They run when a snapshot is compiled
(`validate_snapshot`), which is the gate before activation.

Every method opens its own `tenant_tx`: RLS scopes it to the caller's organization, so another
tenant's record is "not found", never "forbidden".
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import datetime
from typing import Any
from uuid import UUID

from pydantic import BaseModel, ValidationError
from sqlalchemy import Connection, Engine, text

from app.domain.v2.snapshot import DriverV2, Lane, LegV2, ShipmentV2, Site, VehicleV2
from app.platform.db import lock_operational_state, tenant_tx
from app.platform.errors import Conflict, NotFound, TraceDomainError

ITEM_MODELS: dict[str, type[BaseModel]] = {
    "sites": Site,
    "lanes": Lane,
    "vehicles": VehicleV2,
    "drivers": DriverV2,
    "legs": LegV2,
    "shipments": ShipmentV2,
}
SOURCES = frozenset({"manual", "import", "seed"})


class InvalidRecord(TraceDomainError):
    status, code = 422, "VALIDATION_ERROR"


class VersionMismatch(Conflict):
    """The record changed since the caller read it (If-Match). TEN-04 maps it to 409/412."""

    code = "VERSION_MISMATCH"


@dataclass(frozen=True)
class StoredRecord:
    entity: str
    record_id: str
    data: dict[str, Any]
    version: int
    source: str
    updated_at: datetime


def normalise(entity: str, record_id: str, data: dict[str, Any]) -> dict[str, Any]:
    """Validate `data` against the item model of `entity` and return its canonical JSON form.
    Items with an `id` field must carry the record id (it is filled in when missing)."""
    model = ITEM_MODELS.get(entity)
    if model is None:
        raise InvalidRecord(f"unknown network entity {entity!r}", entity=entity)
    payload = dict(data)
    if "id" in model.model_fields:
        payload.setdefault("id", record_id)
        if payload["id"] != record_id:
            raise InvalidRecord("data.id must equal the record id", record_id=record_id)
    try:
        item = model.model_validate(payload)
    except ValidationError as exc:
        raise InvalidRecord(
            f"invalid {entity} record",
            errors=[
                {"loc": ".".join(map(str, e["loc"])), "msg": e["msg"]}
                for e in exc.errors(include_url=False)
            ][:20],
        ) from None
    return item.model_dump(mode="json")


_COLUMNS = "entity, record_id, data, version, source, updated_at"


def _record(row) -> StoredRecord:
    return StoredRecord(
        row.entity, row.record_id, row.data, row.version, row.source, row.updated_at
    )


class NetworkStore:
    def __init__(self, engine: Engine) -> None:
        self.engine = engine

    def list(
        self, tenant_id: UUID, entity: str, *, after: str | None = None, limit: int = 100
    ) -> list[StoredRecord]:
        """Records of one kind ordered by id; `after` is the last id of the previous page."""
        if entity not in ITEM_MODELS:
            raise InvalidRecord(f"unknown network entity {entity!r}", entity=entity)
        with tenant_tx(self.engine, tenant_id) as conn:
            rows = conn.execute(
                text(
                    f"SELECT {_COLUMNS} FROM network_records WHERE entity = :e"
                    " AND (CAST(:a AS text) IS NULL OR record_id > :a)"
                    " ORDER BY record_id LIMIT :n"
                ),
                {"e": entity, "a": after, "n": max(1, min(limit, 500))},
            ).all()
        return [_record(r) for r in rows]

    def get(self, tenant_id: UUID, entity: str, record_id: str) -> StoredRecord | None:
        with tenant_tx(self.engine, tenant_id) as conn:
            row = conn.execute(
                text(
                    f"SELECT {_COLUMNS} FROM network_records WHERE entity = :e AND record_id = :r"
                ),
                {"e": entity, "r": record_id},
            ).first()
        return _record(row) if row else None

    def create(
        self,
        tenant_id: UUID,
        entity: str,
        record_id: str,
        data: dict[str, Any],
        *,
        source: str = "manual",
    ) -> StoredRecord:
        clean = normalise(entity, record_id, data)
        if source not in SOURCES:
            raise InvalidRecord(f"unknown source {source!r}")
        with tenant_tx(self.engine, tenant_id) as conn:
            lock_operational_state(conn, tenant_id, exclusive=False)  # vs approvals (ENG-06)
            row = conn.execute(
                text(
                    "INSERT INTO network_records (tenant_id, entity, record_id, data, source)"
                    " VALUES (:t, :e, :r, CAST(:d AS jsonb), :s)"
                    f" ON CONFLICT DO NOTHING RETURNING {_COLUMNS}"
                ),
                {"t": tenant_id, "e": entity, "r": record_id, "d": json.dumps(clean), "s": source},
            ).first()
        if row is None:
            raise Conflict(f"{entity} record {record_id} already exists", record_id=record_id)
        return _record(row)

    def replace(
        self,
        tenant_id: UUID,
        entity: str,
        record_id: str,
        data: dict[str, Any],
        *,
        expected_version: int,
        source: str = "manual",
    ) -> StoredRecord:
        """Compare-and-set on `version`: the write applies only if nobody changed the record
        since the caller read `expected_version`."""
        clean = normalise(entity, record_id, data)
        with tenant_tx(self.engine, tenant_id) as conn:
            lock_operational_state(conn, tenant_id, exclusive=False)  # vs approvals (ENG-06)
            row = conn.execute(
                text(
                    "UPDATE network_records SET data = CAST(:d AS jsonb), version = version + 1,"
                    " source = :s, updated_at = now()"
                    " WHERE entity = :e AND record_id = :r AND version = :v"
                    f" RETURNING {_COLUMNS}"
                ),
                {
                    "d": json.dumps(clean),
                    "s": source,
                    "e": entity,
                    "r": record_id,
                    "v": expected_version,
                },
            ).first()
            if row is None:
                self._missing_or_stale(conn, entity, record_id)
        return _record(row)

    def delete(
        self, tenant_id: UUID, entity: str, record_id: str, *, expected_version: int
    ) -> None:
        with tenant_tx(self.engine, tenant_id) as conn:
            lock_operational_state(conn, tenant_id, exclusive=False)  # vs approvals (ENG-06)
            deleted = conn.execute(
                text(
                    "DELETE FROM network_records"
                    " WHERE entity = :e AND record_id = :r AND version = :v"
                ),
                {"e": entity, "r": record_id, "v": expected_version},
            ).rowcount
            if not deleted:
                self._missing_or_stale(conn, entity, record_id)

    @staticmethod
    def _missing_or_stale(conn: Connection, entity: str, record_id: str) -> None:
        current = conn.execute(
            text("SELECT version FROM network_records WHERE entity = :e AND record_id = :r"),
            {"e": entity, "r": record_id},
        ).scalar_one_or_none()
        if current is None:
            raise NotFound(f"{entity} record {record_id} not found")
        raise VersionMismatch(
            f"{entity} record {record_id} changed (version {current})", current_version=current
        )


def read_all(conn: Connection) -> list[StoredRecord]:
    """Every record of the tenant bound to `conn`, in one statement (one consistent view),
    ordered deterministically by (entity, record_id). Used by the snapshot compiler."""
    rows = conn.execute(
        text(f"SELECT {_COLUMNS} FROM network_records ORDER BY entity, record_id")
    ).all()
    return [_record(r) for r in rows]
