"""Append-only audit entries with a per-tenant hash chain (jobs-and-events.md#audit-log).

`trace_app` has INSERT and SELECT on `audit_log`, no UPDATE or DELETE. Each entry stores
`hash = sha256(prev_hash || canonical(entry))`. The chain is **tamper-evident** (a changed or
removed entry breaks every later hash; `verify_chain` reports the first broken link). It is
not tamper-proof: whoever controls the database owner role can rewrite the whole chain unless
the latest hash is also kept outside the database (not implemented).
"""

from __future__ import annotations

import hashlib
import json
from datetime import UTC, datetime
from typing import Any
from uuid import UUID

from sqlalchemy import Connection, text


def canonical(value: Any) -> str:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False, default=str)


def chain_hash(prev_hash: str | None, entry: dict[str, Any]) -> str:
    return (
        "sha256:"
        + hashlib.sha256(((prev_hash or "") + "\n" + canonical(entry)).encode()).hexdigest()
    )


def _entry(tenant_id, actor, action, subject, at, data) -> dict[str, Any]:
    return {
        "tenant_id": str(tenant_id),
        "actor": actor,
        "action": action,
        "subject": subject,
        "at": at.astimezone(UTC).isoformat(),
        "data": data,
    }


def append_audit(
    conn: Connection,
    tenant_id: UUID,
    *,
    actor: str,
    action: str,
    subject: str,
    at: datetime,
    data: dict[str, Any],
) -> str:
    """Appends one entry inside the caller's tenant_tx; returns its hash. Writers of one
    tenant serialise on an advisory lock so the chain never forks."""
    conn.execute(
        text("SELECT pg_advisory_xact_lock(hashtextextended(:k, 17))"),
        {"k": f"{tenant_id}|audit"},
    )
    prev = conn.execute(
        text("SELECT hash FROM audit_log ORDER BY id DESC LIMIT 1")
    ).scalar_one_or_none()
    digest = chain_hash(prev, _entry(tenant_id, actor, action, subject, at, data))
    conn.execute(
        text(
            "INSERT INTO audit_log (tenant_id, actor, action, subject, at, data, prev_hash, hash)"
            " VALUES (:t, :a, :ac, :s, :at, CAST(:d AS jsonb), :p, :h)"
        ),
        {
            "t": tenant_id,
            "a": actor,
            "ac": action,
            "s": subject,
            "at": at,
            "d": canonical(data),
            "p": prev,
            "h": digest,
        },
    )
    return digest


def verify_chain(conn: Connection, tenant_id: UUID) -> int | None:
    """Recomputes the tenant's chain (inside its tenant_tx); returns the id of the first
    entry whose hash or link does not match, or None when the chain is intact."""
    prev = None
    for row in conn.execute(
        text(
            "SELECT id, actor, action, subject, at, data, prev_hash, hash"
            " FROM audit_log ORDER BY id"
        )
    ):
        entry = _entry(tenant_id, row.actor, row.action, row.subject, row.at, row.data)
        if row.prev_hash != prev or row.hash != chain_hash(prev, entry):
            return row.id
        prev = row.hash
    return None
