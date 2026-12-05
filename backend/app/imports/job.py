"""`import.validate` job (TEN-05): validate an uploaded network, and keep it when it is valid.

* JSON: a whole WorldSnapshotV2 document. Its `tenant_id` is replaced by the importing
  organization (an upload can never claim another tenant).
* CSV: one kind of record (`entity`), merged with the organization's current records of the
  other kinds and the settings of its latest snapshot (a first import must be JSON).

The full document goes through `validate_snapshot`: the report lists every issue with its
stable code. An invalid network is a normal outcome (the job succeeds with `valid = false`)
and nothing is stored. A valid one, in the job's fenced success transaction:
* replaces the network records (all of them for JSON, the uploaded kind for CSV), source
  "import";
* stores the snapshot, inactive (content-addressed: re-importing the same network reuses it)
  and emits `snapshot.created`. Activation is a separate, explicit step (TEN-06).
"""

from __future__ import annotations

import json
from typing import Any, Literal
from uuid import UUID

from pydantic import Field, model_validator
from sqlalchemy import text

from app.domain.v2.common import V2Model
from app.domain.v2.jobs import JobKind
from app.domain.v2.snapshot import WorldSnapshotV2
from app.domain.v2.validation import validate_snapshot
from app.imports.csv_records import CsvError, parse
from app.jobs.handlers import Finalize, JobContext, JobSpec, PermanentError, register
from app.platform.db import lock_operational_state, tenant_tx
from app.platform.network_store import read_all
from app.platform.snapshot_store import NoBaseline, SnapshotStore, build_document

ENTITIES = ("sites", "lanes", "vehicles", "drivers", "legs", "shipments")


class ImportJob(V2Model):
    format: Literal["json", "csv"]
    entity: Literal["sites", "lanes", "vehicles", "drivers", "legs", "shipments"] | None = None
    document: dict[str, Any] | None = None
    csv: str | None = Field(default=None, max_length=2_000_000)

    @model_validator(mode="after")
    def _shape(self) -> ImportJob:
        if self.format == "json" and self.document is None:
            raise ValueError("a JSON import needs `document`")
        if self.format == "csv" and (self.csv is None or self.entity is None):
            raise ValueError("a CSV import needs `csv` and `entity`")
        return self


def _record_id(entity: str, item: dict[str, Any]) -> str:
    if entity == "lanes":
        return f"{item.get('origin')}-{item.get('destination')}"
    return str(item.get("id"))


def _csv_document(ctx: JobContext, payload: ImportJob) -> dict[str, Any]:
    try:
        rows = parse(payload.csv or "")
    except CsvError as exc:
        raise PermanentError("CSV_UNREADABLE", str(exc)) from None
    with tenant_tx(ctx.engine, ctx.tenant_id) as conn:
        try:
            settings = SnapshotStore._latest_settings(conn)
        except NoBaseline:
            raise PermanentError(
                "NO_BASELINE_SNAPSHOT",
                "import the whole network as JSON first; CSV files update one kind of record",
            ) from None
        records = [r for r in read_all(conn) if r.entity != payload.entity]
        top = conn.execute(
            text("SELECT coalesce(max(revision), 0) FROM snapshots WHERE snapshot_id = :s"),
            {"s": settings.snapshot_id},
        ).scalar_one()
    document = build_document(
        ctx.tenant_id, settings.model_copy(update={"revision": top + 1}), records
    )
    document[payload.entity] = rows
    return document


def _write(tenant_id: UUID, entities: tuple[str, ...], snapshot: WorldSnapshotV2, digest: str):
    def write(conn) -> None:
        lock_operational_state(conn, tenant_id, exclusive=False)  # vs approvals (ENG-06)
        for entity in entities:
            conn.execute(text("DELETE FROM network_records WHERE entity = :e"), {"e": entity})
            for item in getattr(snapshot, entity):
                data = item.model_dump(mode="json")
                conn.execute(
                    text(
                        "INSERT INTO network_records (tenant_id, entity, record_id, data, source)"
                        " VALUES (:t, :e, :r, CAST(:d AS jsonb), 'import')"
                    ),
                    {
                        "t": tenant_id,
                        "e": entity,
                        "r": _record_id(entity, data),
                        "d": json.dumps(data),
                    },
                )
        row, created = SnapshotStore._insert(conn, tenant_id, snapshot, digest)
        if created:
            SnapshotStore._outbox(conn, tenant_id, row, activated=False)

    return write


def validate_import(ctx: JobContext, payload: ImportJob) -> dict[str, Any] | Finalize:
    if ctx.engine is None:
        raise PermanentError("NO_DATABASE", "import.validate needs the platform database")
    ctx.progress(0.1, "reading the file")
    if payload.format == "json":
        document = {**(payload.document or {}), "tenant_id": str(ctx.tenant_id)}
        entities = ENTITIES
    else:
        document = _csv_document(ctx, payload)
        entities = (payload.entity,)
    ctx.progress(0.5, "validating")
    report = validate_snapshot(document)
    result: dict[str, Any] = {
        "schema": "import.validate/1",
        "format": payload.format,
        "entity": payload.entity,
        "valid": report.valid,
        "report": report.model_dump(mode="json"),
        "snapshot_uuid": None,
        "content_hash": report.snapshot_hash,
    }
    if not report.valid:
        return result
    snapshot = WorldSnapshotV2.model_validate(document)
    return Finalize(result, _write(ctx.tenant_id, entities, snapshot, report.snapshot_hash))


register(
    JobSpec(
        JobKind.IMPORT_VALIDATE,
        ImportJob,
        validate_import,
        permission="import:run",
        timeout_s=300,
        direct=False,
    )
)
