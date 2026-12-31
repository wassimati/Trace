"""The tenant's operational state lock and freshness check (ENG-06).

Operational state = the active snapshot plus the network records it was compiled from.
Approving a plan must see that state unchanged from the check to the commit (no
time-of-check/time-of-use gap), without holding a lock during simulations.

* `lock_operational_state(conn, tenant, exclusive=True)`: approval. Waits for in-flight
  network writes and activations of that tenant to commit, and blocks new ones until the
  approval commits.
* `lock_operational_state(conn, tenant, exclusive=False)`: network record writes and snapshot
  activation (shared among themselves, so editors never block each other).

Transaction-level PostgreSQL advisory locks: released at commit or rollback, shared by every
API and worker process (no process-local lock), scoped to one tenant.

`pending_changes(conn, tenant, active_body, active_created_at)` compiles the current network
records with the active snapshot's settings, exactly as `SnapshotStore.compile` would, and
compares the CONTENT (watermarks aside, records in canonical order). Separately, any record
updated after the active snapshot row was created counts as a change, even an edit that was
later reverted. The exception is a record added and then deleted again: nothing remains newer
than the snapshot and the content is identical, so nothing is reported. That is correct for
freshness. Approving twice is prevented by decision claims (D-39), not by this check.

Why not compare the embedded watermark: a snapshot does not always come from `compile`. An
import (TEN-05) stores the uploaded document, with the file's own watermark, and writes the
records from it in the same transaction. Its records then carry that transaction's time, so the
recompiled watermark never equals the stored one, and every imported snapshot looked "edited
since compile" forever (found on the local V2 platform, 2026-12-06). The row's `created_at` is
the same transaction time as the records it was written with, so "updated after created_at"
means what the watermark meant, for compiled and imported snapshots alike.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any
from uuid import UUID

from sqlalchemy import Connection

from app.domain.v2.snapshot import WorldSnapshotV2, content_hash
from app.platform.db import lock_operational_state
from app.platform.network_store import read_all
from app.platform.snapshot_store import CompileSettings, build_document

ENTITIES = ("sites", "lanes", "vehicles", "drivers", "legs", "shipments")
MAX_REPORTED_CHANGES = 50


def _key(entity: str, item: dict[str, Any]) -> str:
    return item.get("id") or f"{item.get('origin')}-{item.get('destination')}"


def pending_changes(
    conn: Connection, tenant_id: UUID, active_body: dict, active_created_at: datetime
) -> list[dict[str, str]]:
    """[] when the records compile to the active snapshot's content and none was updated after
    the snapshot row was created; otherwise the changed records ({entity, id, change:
    added|removed|modified}), or one `watermark` entry when only the edit time differs (a
    record was edited and restored)."""
    records = read_all(conn)
    settings = CompileSettings.model_validate(
        {k: active_body[k] for k in CompileSettings.model_fields}
    )
    document = build_document(tenant_id, settings, records)
    same_content = _hash_without_watermarks(document) == _hash_without_watermarks(active_body)
    edited_after = any(r.updated_at > active_created_at for r in records)
    if same_content and not edited_after:
        return []
    changes: list[dict[str, str]] = []
    for entity in ENTITIES:
        old = {_key(entity, i): i for i in active_body.get(entity, [])}
        new = {_key(entity, i): i for i in document[entity]}
        for rid in sorted(old.keys() | new.keys()):
            if rid not in new:
                changes.append({"entity": entity, "id": rid, "change": "removed"})
            elif rid not in old:
                changes.append({"entity": entity, "id": rid, "change": "added"})
            elif _canonical(entity, old[rid]) != _canonical(entity, new[rid]):
                changes.append({"entity": entity, "id": rid, "change": "modified"})
    if not changes:
        changes.append({"entity": "network", "id": "watermark", "change": "edited since compile"})
    return changes[:MAX_REPORTED_CHANGES]


def _hash_without_watermarks(document: dict) -> str:
    """Content identity for freshness: watermarks aside and records in canonical order (an
    imported file may list lanes or any records in another order than `compile` does)."""
    ordered = {e: sorted(document.get(e, []), key=lambda i, e=e: _key(e, i)) for e in ENTITIES}
    return content_hash(WorldSnapshotV2.model_validate({**document, **ordered, "watermarks": []}))


def _canonical(entity: str, item: dict) -> Any:
    """Compare through the snapshot item model, so defaults and key order do not matter."""
    model = WorldSnapshotV2.model_fields[entity].annotation.__args__[0]  # tuple[Item, ...]
    return model.model_validate(item).model_dump(mode="json")


__all__ = ["lock_operational_state", "pending_changes"]
