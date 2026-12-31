"""Driver acknowledgement links (TEN-08, Aya 1; contract D-77, security requirements D-78).

A manager creates one link per driver of an APPROVED decision. The driver opens it (no login)
and presses "I got it"; the time is recorded once. Acknowledgement means the driver confirmed
RECEIPT of the instruction; it does not prove the instruction was carried out.

* Single decision: a link belongs to one (decision, driver) pair.
* At most one live link per (decision, driver): live = unanswered, unrevoked, unexpired. A new
  link may be issued after the old one expired or was revoked (the expired one is marked
  superseded in the same transaction; a partial unique index enforces the rule).
* Expiring: 24 hours by default, 72 at most. An expired link answers 410.
* Revocable: a pending link can be revoked (410 `revoked` afterwards). An acknowledged link
  cannot (409): the receipt is kept.
* Signed: the token is 256 random bits issued by the server. Only its SHA-256 is stored, so
  a token the server did not issue never matches, and a leaked table row cannot be replayed.
  The token is shown once, when the link is created, and never in audit entries or GETs.
* Out of the URL path (D-78): the public endpoint takes the token in the JSON body, and the
  driver page reads it from the URL fragment (`/ack#<token>`), which browsers never send.
* Public answer: `trace_acknowledge` (SECURITY DEFINER, migration 0005b) looks the hash up
  without tenant context. The client gets only the outcome; the server uses the link's tenant
  to audit the acknowledgement in the same transaction.
"""

from __future__ import annotations

import hashlib
import secrets
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from uuid import UUID

from sqlalchemy import Connection, Engine, text

from app.api.v2.schemas import Acknowledgement, AcknowledgementLinkState
from app.platform.audit import append_audit
from app.platform.db import system_tx, tenant_tx
from app.platform.errors import Conflict, NotFound, TraceDomainError
from app.platform.ids import new_id

TOKEN_PREFIX = "ack."
DEFAULT_HOURS = 24
MAX_HOURS = 72
MAX_DRIVERS = 50


class LinkGone(TraceDomainError):
    """410: the link expired or was revoked. `details.reason` says which."""

    status, code = 410, "GONE"


class InvalidLinkRequest(TraceDomainError):
    status, code = 422, "VALIDATION_ERROR"


def new_token() -> str:
    return TOKEN_PREFIX + secrets.token_urlsafe(32)


def token_hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


@dataclass(frozen=True)
class IssuedLink:
    link_id: UUID
    driver_id: str
    token: str
    expires_at: datetime


@dataclass(frozen=True)
class LinkStatus:
    link_id: UUID
    driver_id: str
    state: AcknowledgementLinkState
    created_at: datetime
    expires_at: datetime
    acknowledged_at: datetime | None
    revoked_at: datetime | None


def _state(row, now: datetime) -> AcknowledgementLinkState:
    if row.acknowledged_at is not None:
        return AcknowledgementLinkState.ACKNOWLEDGED
    if row.revoked_at is not None:
        return AcknowledgementLinkState.REVOKED
    if row.superseded_at is not None or row.expires_at <= now:
        return AcknowledgementLinkState.EXPIRED
    return AcknowledgementLinkState.PENDING


def _decision(conn: Connection, decision_id: UUID):
    """The decision's latest row in the caller's tenant (404 if none)."""
    row = conn.execute(
        text(
            "SELECT status, snapshot_hash FROM decisions WHERE id = :d"
            " ORDER BY sequence DESC LIMIT 1"
        ),
        {"d": decision_id},
    ).first()
    if row is None:
        raise NotFound("decision not found")
    return row


def _lock_decision_links(conn: Connection, tenant_id: UUID, decision_id: UUID) -> None:
    """Serialises issuing and revoking for one decision, so two planners pressing at once get
    a clean 409 instead of a unique-index error."""
    conn.execute(
        text("SELECT pg_advisory_xact_lock(hashtextextended(:k, 19))"),
        {"k": f"{tenant_id}|{decision_id}|ack-links"},
    )


class AcknowledgementStore:
    def __init__(self, engine: Engine) -> None:
        self.engine = engine

    def issue(
        self,
        tenant_id: UUID,
        decision_id: UUID,
        driver_ids: list[str],
        *,
        actor: UUID,
        hours: int = DEFAULT_HOURS,
        now: datetime | None = None,
    ) -> list[IssuedLink]:
        """One new link per driver. Refuses (409) a driver who still has a live link for this
        decision: a live link is never replaced, so an answer can never be lost. After expiry
        or revocation a new link may be issued."""
        if not 1 <= hours <= MAX_HOURS:
            raise InvalidLinkRequest(f"a link lasts between 1 and {MAX_HOURS} hours")
        if not 1 <= len(driver_ids) <= MAX_DRIVERS or any(
            not 1 <= len(d) <= 64 for d in driver_ids
        ):
            raise InvalidLinkRequest(f"name 1 to {MAX_DRIVERS} drivers (1 to 64 characters each)")
        drivers = sorted(set(driver_ids))
        if len(drivers) != len(driver_ids):
            raise InvalidLinkRequest("each driver may be named only once")
        now = now or datetime.now(UTC)
        expires = now + timedelta(hours=hours)
        out: list[IssuedLink] = []
        with tenant_tx(self.engine, tenant_id) as conn:
            decision = _decision(conn, decision_id)
            if decision.status != "APPROVED":
                raise Conflict(
                    "links are made only for an approved decision", status=decision.status
                )
            known = set(
                conn.execute(
                    text(
                        "SELECT d->>'id' FROM snapshots s,"
                        " jsonb_array_elements(s.body->'drivers') d"
                        " WHERE s.content_hash = :h AND d->>'id' = ANY(:ids)"
                    ),
                    {"h": decision.snapshot_hash, "ids": drivers},
                ).scalars()
            )
            if missing := [d for d in drivers if d not in known]:
                raise NotFound("unknown driver in this decision's network", drivers=missing)
            _lock_decision_links(conn, tenant_id, decision_id)
            open_links = (
                "decision_id = :d AND driver_id = ANY(:ids) AND acknowledged_at IS NULL"
                " AND revoked_at IS NULL AND superseded_at IS NULL"
            )
            live = list(
                conn.execute(
                    text(
                        f"SELECT driver_id FROM acknowledgements WHERE {open_links}"
                        " AND expires_at > :now ORDER BY driver_id"
                    ),
                    {"d": decision_id, "ids": drivers, "now": now},
                ).scalars()
            )
            if live:
                raise Conflict(
                    "these drivers already have a live link for this decision: revoke it first",
                    drivers=live,
                )
            conn.execute(
                text(
                    f"UPDATE acknowledgements SET superseded_at = :now WHERE {open_links}"
                    " AND expires_at <= :now"
                ),
                {"d": decision_id, "ids": drivers, "now": now},
            )
            for driver in drivers:
                token = new_token()
                link_id = new_id()
                conn.execute(
                    text(
                        "INSERT INTO acknowledgements (id, tenant_id, decision_id, driver_id,"
                        " token_hash, created_by, created_at, expires_at)"
                        " VALUES (:id, :t, :d, :drv, :h, :by, :now, :exp)"
                    ),
                    {
                        "id": link_id,
                        "t": tenant_id,
                        "d": decision_id,
                        "drv": driver,
                        "h": token_hash(token),
                        "by": actor,
                        "now": now,
                        "exp": expires,
                    },
                )
                out.append(IssuedLink(link_id, driver, token, expires))
            append_audit(
                conn,
                tenant_id,
                actor=str(actor),
                action="acknowledgement.links_issued",
                subject=f"decision:{decision_id}",
                at=now,
                data={
                    "links": [{"link_id": str(i.link_id), "driver_id": i.driver_id} for i in out],
                    "expires_at": expires.isoformat(),
                },
            )
        return out

    def status(
        self, tenant_id: UUID, decision_id: UUID, *, now: datetime | None = None
    ) -> list[LinkStatus]:
        """Every link of the decision, oldest first per driver, without tokens. 404 if the
        decision is not in this tenant."""
        now = now or datetime.now(UTC)
        with tenant_tx(self.engine, tenant_id) as conn:
            _decision(conn, decision_id)
            rows = conn.execute(
                text(
                    "SELECT id, driver_id, created_at, expires_at, acknowledged_at, revoked_at,"
                    " superseded_at FROM acknowledgements WHERE decision_id = :d"
                    " ORDER BY driver_id, created_at, id"
                ),
                {"d": decision_id},
            ).all()
        return [
            LinkStatus(
                r.id,
                r.driver_id,
                _state(r, now),
                r.created_at,
                r.expires_at,
                r.acknowledged_at,
                r.revoked_at,
            )
            for r in rows
        ]

    def revoke(
        self,
        tenant_id: UUID,
        decision_id: UUID,
        link_id: UUID,
        *,
        actor: UUID,
        now: datetime | None = None,
    ) -> None:
        """Revokes a link (audited). Revoking twice is fine. 409 once acknowledged."""
        now = now or datetime.now(UTC)
        with tenant_tx(self.engine, tenant_id) as conn:
            _decision(conn, decision_id)
            _lock_decision_links(conn, tenant_id, decision_id)
            row = conn.execute(
                text(
                    "SELECT driver_id, acknowledged_at, revoked_at FROM acknowledgements"
                    " WHERE id = :id AND decision_id = :d FOR UPDATE"
                ),
                {"id": link_id, "d": decision_id},
            ).first()
            if row is None:
                raise NotFound("link not found")
            if row.acknowledged_at is not None:
                raise Conflict("the driver already confirmed this link; the receipt is kept")
            if row.revoked_at is not None:
                return
            conn.execute(
                text(
                    "UPDATE acknowledgements SET revoked_at = :now, revoked_by = :by WHERE id = :id"
                ),
                {"now": now, "by": actor, "id": link_id},
            )
            append_audit(
                conn,
                tenant_id,
                actor=str(actor),
                action="acknowledgement.link_revoked",
                subject=f"decision:{decision_id}",
                at=now,
                data={"link_id": str(link_id), "driver_id": row.driver_id},
            )

    def acknowledge(self, token: str) -> Acknowledgement:
        """The driver's answer. Pressing twice is fine: the first time is kept. The first
        acknowledgement is audited (without the token) in the same transaction."""
        if not token.startswith(TOKEN_PREFIX) or len(token) > 100:
            raise NotFound("this link is not valid")
        with system_tx(self.engine) as conn:
            row = conn.execute(
                text(
                    "SELECT outcome, acknowledged_at, link_id, tenant_id, decision_id,"
                    " driver_id FROM trace_acknowledge(:h)"
                ),
                {"h": token_hash(token)},
            ).one()
            if row.outcome == "acknowledged":
                # tenant from the link row, never from the client
                conn.execute(
                    text("SELECT set_config('app.tenant_id', :t, true)"),
                    {"t": str(row.tenant_id)},
                )
                append_audit(
                    conn,
                    row.tenant_id,
                    actor=f"driver:{row.driver_id}",
                    action="acknowledgement.acknowledged",
                    subject=f"decision:{row.decision_id}",
                    at=row.acknowledged_at,
                    data={"link_id": str(row.link_id), "driver_id": row.driver_id},
                )
        if row.outcome == "unknown":
            raise NotFound("this link is not valid")
        if row.outcome == "revoked":
            raise LinkGone(
                "this link was cancelled: ask your planner for a new one", reason="revoked"
            )
        if row.outcome == "expired":
            raise LinkGone(
                "this link has expired: ask your planner for a new one", reason="expired"
            )
        return Acknowledgement(acknowledged=True, at=row.acknowledged_at)
