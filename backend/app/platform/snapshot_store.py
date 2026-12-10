"""Snapshot repository and compiler (PLT-02). Activation API: TEN-06 (Aya 1).

* Snapshots are immutable (database trigger) and stored once per (tenant, content hash).
* `compile_snapshot` reads every network record of the tenant in ONE statement (one
  consistent view), builds a WorldSnapshotV2, validates it with `validate_snapshot` and, if it
  has no error, stores it together with a `snapshot.created` outbox row in the same
  transaction. The compile is deterministic: the same records and settings give the same
  content hash. The watermark is the newest record update time, never "now", so compiling
  twice deduplicates instead of creating a second snapshot.
* `activate` moves the tenant's active pointer in one transaction (partial unique index: at
  most one active snapshot per tenant) and writes a `snapshot.created` outbox row with
  `activated = true`. Only snapshots stored by the compiler (therefore valid) exist here.
"""

from __future__ import annotations

import base64
import json
from dataclasses import dataclass
from datetime import datetime
from typing import Annotated
from uuid import UUID

from pydantic import Field
from sqlalchemy import Connection, Engine, text

from app.domain.v2.common import EntityId, UtcDatetime, V2Model
from app.domain.v2.integrations import ImportValidationReport
from app.domain.v2.snapshot import (
    SCHEMA_VERSION,
    CostModelV2,
    WatermarkSource,
    WorldSnapshotV2,
)
from app.domain.v2.validation import validate_snapshot
from app.domain.world import OperationalRules
from app.platform.db import lock_operational_state, tenant_tx
from app.platform.errors import Conflict, NotFound, TraceDomainError
from app.platform.ids import new_id
from app.platform.network_store import read_all


class CompileSettings(V2Model):
    """Snapshot-level settings that are not network records. Payload of `snapshot.compile`."""

    snapshot_id: EntityId
    revision: Annotated[int, Field(ge=1, strict=True)] = 1
    name: str = Field(min_length=1, max_length=120)
    epoch: UtcDatetime
    """UTC instant of engine minute 0."""
    horizon_min: Annotated[int, Field(gt=0, le=20_160, strict=True)] = 1440
    synthetic: bool
    """Must be stated explicitly; TRACE currently runs on synthetic data only."""
    rules: OperationalRules = OperationalRules()
    costs: CostModelV2 = CostModelV2()


@dataclass(frozen=True)
class SnapshotRow:
    snapshot_uuid: UUID
    snapshot_id: str
    revision: int
    content_hash: str
    active: bool
    created_at: datetime


@dataclass(frozen=True)
class CompileOutcome:
    report: ImportValidationReport
    snapshot: SnapshotRow | None
    """None when the report has errors (nothing is stored)."""
    created: bool
    """False when an identical snapshot already existed (deduplicated)."""


class CompileJob(V2Model):
    """Payload of the `snapshot.compile` job. Without `settings`, the tenant's latest snapshot
    supplies them (POST /snapshots); its revision is bumped only when the content changed."""

    settings: CompileSettings | None = None


class NoBaseline(Conflict):
    code = "NO_BASELINE_SNAPSHOT"


class InvalidCursor(TraceDomainError):
    status, code = 422, "VALIDATION_ERROR"


_COLUMNS = "id, snapshot_id, revision, content_hash, active, created_at"


def _row(r) -> SnapshotRow:
    return SnapshotRow(r.id, r.snapshot_id, r.revision, r.content_hash, r.active, r.created_at)


def build_document(tenant_id: UUID, settings: CompileSettings, records) -> dict:
    """The snapshot document from records, in canonical order (records arrive sorted)."""
    groups: dict[str, list] = {
        k: [] for k in ("sites", "lanes", "vehicles", "drivers", "legs", "shipments")
    }
    for r in records:
        groups[r.entity].append(r.data)
    groups["lanes"].sort(key=lambda x: (x.get("origin", ""), x.get("destination", "")))
    newest = max((r.updated_at for r in records), default=settings.epoch)
    return {
        "schema_version": SCHEMA_VERSION,
        "snapshot_id": settings.snapshot_id,
        "revision": settings.revision,
        "tenant_id": str(tenant_id),
        "synthetic": settings.synthetic,
        "name": settings.name,
        "epoch": settings.epoch.isoformat(),
        "horizon_min": settings.horizon_min,
        **groups,
        "rules": settings.rules.model_dump(mode="json"),
        "costs": settings.costs.model_dump(mode="json"),
        "watermarks": [
            {
                "source": WatermarkSource.MANUAL.value,
                "name": "network_records",
                "observed_at": newest.isoformat(),
                "record_count": len(records),
            }
        ],
    }


class SnapshotStore:
    def __init__(self, engine: Engine) -> None:
        self.engine = engine

    # ------------------------------------------------------------- compile

    def compile(self, tenant_id: UUID, settings: CompileSettings | None = None) -> CompileOutcome:
        with tenant_tx(self.engine, tenant_id) as conn:
            records = read_all(conn)
            if settings is None:
                settings = self._latest_settings(conn)
                document = build_document(tenant_id, settings, records)
                if not self._hash_exists(conn, document):
                    top = conn.execute(
                        text("SELECT max(revision) FROM snapshots WHERE snapshot_id = :s"),
                        {"s": settings.snapshot_id},
                    ).scalar_one()
                    settings = settings.model_copy(update={"revision": top + 1})
            document = build_document(tenant_id, settings, records)
            report = validate_snapshot(document)
            if not report.valid:
                return CompileOutcome(report, None, False)
            snapshot = WorldSnapshotV2.model_validate(document)
            row, created = self._insert(conn, tenant_id, snapshot, report.snapshot_hash)
            if created:
                self._outbox(conn, tenant_id, row, activated=False)
            return CompileOutcome(report, row, created)

    @staticmethod
    def _latest_settings(conn: Connection) -> CompileSettings:
        body = conn.execute(
            text("SELECT body FROM snapshots ORDER BY created_at DESC, id DESC LIMIT 1")
        ).scalar_one_or_none()
        if body is None:
            raise NoBaseline(
                "no snapshot yet: create the first one with a snapshot.compile job and explicit"
                " settings (POST /jobs) or an import"
            )
        return CompileSettings.model_validate({k: body[k] for k in CompileSettings.model_fields})

    @staticmethod
    def _hash_exists(conn: Connection, document: dict) -> bool:
        report = validate_snapshot(document)
        if not report.valid:
            return False
        return (
            conn.execute(
                text("SELECT 1 FROM snapshots WHERE content_hash = :h"),
                {"h": report.snapshot_hash},
            ).first()
            is not None
        )

    def has_baseline(self, tenant_id: UUID) -> bool:
        with tenant_tx(self.engine, tenant_id) as conn:
            return conn.execute(text("SELECT 1 FROM snapshots LIMIT 1")).first() is not None

    def owns_hash(self, tenant_id: UUID, content_hash: str) -> bool:
        with tenant_tx(self.engine, tenant_id) as conn:
            return (
                conn.execute(
                    text("SELECT 1 FROM snapshots WHERE content_hash = :h"), {"h": content_hash}
                ).first()
                is not None
            )

    @staticmethod
    def _insert(conn: Connection, tenant_id: UUID, snapshot: WorldSnapshotV2, digest: str):
        row = conn.execute(
            text(
                "INSERT INTO snapshots (id, tenant_id, snapshot_id, revision, content_hash, body)"
                " VALUES (:i, :t, :s, :r, :h, CAST(:b AS jsonb))"
                f" ON CONFLICT (tenant_id, content_hash) DO NOTHING RETURNING {_COLUMNS}"
            ),
            {
                "i": new_id(),
                "t": tenant_id,
                "s": snapshot.snapshot_id,
                "r": snapshot.revision,
                "h": digest,
                "b": snapshot.model_dump_json(),
            },
        ).first()
        if row is not None:
            return _row(row), True
        existing = conn.execute(
            text(f"SELECT {_COLUMNS} FROM snapshots WHERE content_hash = :h"), {"h": digest}
        ).one()
        return _row(existing), False

    # ------------------------------------------------------------- reads

    def get(self, tenant_id: UUID, snapshot_uuid: UUID) -> WorldSnapshotV2 | None:
        with tenant_tx(self.engine, tenant_id) as conn:
            body = conn.execute(
                text("SELECT body FROM snapshots WHERE id = :i"), {"i": snapshot_uuid}
            ).scalar_one_or_none()
        return None if body is None else WorldSnapshotV2.model_validate(body)

    def load_by_hash(self, tenant_id: UUID, content_hash: str) -> WorldSnapshotV2 | None:
        """What a worker uses to load the exact, immutable input of a job. RLS makes another
        tenant's snapshot invisible, even with the right hash; the hash is re-checked."""
        from app.domain.v2.snapshot import content_hash as digest

        with tenant_tx(self.engine, tenant_id) as conn:
            body = conn.execute(
                text("SELECT body FROM snapshots WHERE content_hash = :h"), {"h": content_hash}
            ).scalar_one_or_none()
        if body is None:
            return None
        snapshot = WorldSnapshotV2.model_validate(body)
        if digest(snapshot) != content_hash:  # defence in depth: never run on altered input
            raise TraceDomainError("stored snapshot does not match its content hash")
        return snapshot

    def summary(self, tenant_id: UUID, snapshot_uuid: UUID) -> SnapshotRow | None:
        with tenant_tx(self.engine, tenant_id) as conn:
            row = conn.execute(
                text(f"SELECT {_COLUMNS} FROM snapshots WHERE id = :i"), {"i": snapshot_uuid}
            ).first()
        return _row(row) if row else None

    def active(self, tenant_id: UUID) -> SnapshotRow | None:
        with tenant_tx(self.engine, tenant_id) as conn:
            row = conn.execute(text(f"SELECT {_COLUMNS} FROM snapshots WHERE active")).first()
        return _row(row) if row else None

    def list(
        self, tenant_id: UUID, *, cursor: str | None = None, limit: int = 50
    ) -> tuple[list[SnapshotRow], str | None]:
        """Newest first. The cursor is opaque (base64 of the last row's time and id)."""
        after = _decode(cursor) if cursor else None
        limit = max(1, min(limit, 200))
        with tenant_tx(self.engine, tenant_id) as conn:
            rows = conn.execute(
                text(
                    f"SELECT {_COLUMNS} FROM snapshots"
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
        page = [_row(r) for r in rows[:limit]]
        more = len(rows) > limit
        return page, _encode(page[-1]) if more else None

    # ------------------------------------------------------------- activation (for TEN-06)

    def activate(self, tenant_id: UUID, snapshot_uuid: UUID) -> SnapshotRow:
        """Make a stored snapshot the active one. Activating the active snapshot is a no-op
        (no second outbox event). Concurrent activations of one tenant serialise on an
        advisory lock."""
        with tenant_tx(self.engine, tenant_id) as conn:
            lock_operational_state(conn, tenant_id, exclusive=False)  # vs approvals (ENG-06)
            # activations of one tenant run one at a time: row locks on two different targets
            # do not serialise them, and the second would break snapshots_one_active
            conn.execute(
                text("SELECT pg_advisory_xact_lock(hashtextextended(:k, 19))"),
                {"k": f"{tenant_id}|activate"},
            )
            target = conn.execute(
                text(f"SELECT {_COLUMNS} FROM snapshots WHERE id = :i FOR UPDATE"),
                {"i": snapshot_uuid},
            ).first()
            if target is None:
                raise NotFound("snapshot not found")
            if target.active:
                return _row(target)
            conn.execute(text("UPDATE snapshots SET active = false WHERE active"))
            row = conn.execute(
                text(f"UPDATE snapshots SET active = true WHERE id = :i RETURNING {_COLUMNS}"),
                {"i": snapshot_uuid},
            ).one()
            self._outbox(conn, tenant_id, _row(row), activated=True)
            return _row(row)

    @staticmethod
    def _outbox(conn: Connection, tenant_id: UUID, row: SnapshotRow, *, activated: bool) -> None:
        conn.execute(
            text(
                "INSERT INTO outbox (tenant_id, topic, payload)"
                " VALUES (:t, 'snapshot.created', CAST(:p AS jsonb))"
            ),
            {
                "t": tenant_id,
                "p": json.dumps(
                    {
                        "snapshot_uuid": str(row.snapshot_uuid),
                        "content_hash": row.content_hash,
                        "activated": activated,
                    }
                ),
            },
        )


def _encode(row: SnapshotRow) -> str:
    return encode_cursor(row.created_at, row.snapshot_uuid)


def encode_cursor(created_at: datetime, ident: UUID) -> str:
    """Opaque keyset cursor (newest-first lists): base64 of the last row's time and id."""
    raw = f"{created_at.isoformat()}|{ident}"
    return base64.urlsafe_b64encode(raw.encode()).decode()


def decode_cursor(cursor: str) -> tuple[str, str]:
    return _decode(cursor)


def _decode(cursor: str) -> tuple[str, str]:
    try:
        when, ident = base64.urlsafe_b64decode(cursor.encode()).decode().split("|")
        datetime.fromisoformat(when)
        UUID(ident)
    except (ValueError, UnicodeDecodeError):
        raise InvalidCursor("invalid cursor") from None
    return when, ident
