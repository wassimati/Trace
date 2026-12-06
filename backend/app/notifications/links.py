"""Driver acknowledgement links (TEN-08, Aya 1).

A manager creates one link per driver of an APPROVED decision. The driver opens it (no login)
and presses "I got it"; the time is recorded once.

* Single decision: a link belongs to one (decision, driver) pair; the table allows one link
  per pair.
* Expiring: 24 hours by default, 72 at most. An expired link answers 410.
* Signed: the token is 256 random bits issued by the server. Only its SHA-256 is stored, so
  a token the server did not issue never matches, and a leaked table row cannot be replayed.
  The token is shown once, when the link is created.
* Public answer: `trace_acknowledge` (SECURITY DEFINER, migration 0005) looks the hash up
  without tenant context and returns only the outcome, never another tenant's data.
"""

from __future__ import annotations

import hashlib
import secrets
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from uuid import UUID

from sqlalchemy import Engine, text

from app.api.v2.schemas import Acknowledgement
from app.platform.audit import append_audit
from app.platform.db import system_tx, tenant_tx
from app.platform.errors import Conflict, NotFound, TraceDomainError
from app.platform.ids import new_id

TOKEN_PREFIX = "ack."
DEFAULT_HOURS = 24
MAX_HOURS = 72


class LinkExpired(TraceDomainError):
    status, code = 410, "GONE"


class InvalidLinkRequest(TraceDomainError):
    status, code = 422, "VALIDATION_ERROR"


def new_token() -> str:
    return TOKEN_PREFIX + secrets.token_urlsafe(32)


def token_hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


@dataclass(frozen=True)
class IssuedLink:
    driver_id: str
    token: str
    expires_at: datetime


@dataclass(frozen=True)
class LinkStatus:
    driver_id: str
    created_at: datetime
    expires_at: datetime
    acknowledged_at: datetime | None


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
        """One new link per driver. Refuses (409) a driver who already has a link for this
        decision: links are never replaced, so an answer can never be lost."""
        if not 1 <= hours <= MAX_HOURS:
            raise InvalidLinkRequest(f"a link lasts between 1 and {MAX_HOURS} hours")
        drivers = sorted(set(driver_ids))
        if not drivers or any(not 1 <= len(d) <= 64 for d in drivers):
            raise InvalidLinkRequest("name one or more drivers (1 to 64 characters each)")
        now = now or datetime.now(UTC)
        expires = now + timedelta(hours=hours)
        out: list[IssuedLink] = []
        with tenant_tx(self.engine, tenant_id) as conn:
            status = conn.execute(
                text("SELECT status FROM decisions WHERE id = :d ORDER BY sequence DESC LIMIT 1"),
                {"d": decision_id},
            ).scalar_one_or_none()
            if status is None:
                raise NotFound("decision not found")
            if status != "APPROVED":
                raise Conflict("links are made only for an approved decision", status=status)
            known = set(
                conn.execute(
                    text(
                        "SELECT record_id FROM network_records"
                        " WHERE entity = 'drivers' AND record_id = ANY(:ids)"
                    ),
                    {"ids": drivers},
                ).scalars()
            )
            if missing := [d for d in drivers if d not in known]:
                raise NotFound("unknown driver", drivers=missing)
            taken = list(
                conn.execute(
                    text(
                        "SELECT driver_id FROM acknowledgements"
                        " WHERE decision_id = :d AND driver_id = ANY(:ids) ORDER BY driver_id"
                    ),
                    {"d": decision_id, "ids": drivers},
                ).scalars()
            )
            if taken:
                raise Conflict("these drivers already have a link for this decision", drivers=taken)
            for driver in drivers:
                token = new_token()
                conn.execute(
                    text(
                        "INSERT INTO acknowledgements (id, tenant_id, decision_id, driver_id,"
                        " token_hash, created_by, created_at, expires_at)"
                        " VALUES (:id, :t, :d, :drv, :h, :by, :now, :exp)"
                    ),
                    {
                        "id": new_id(),
                        "t": tenant_id,
                        "d": decision_id,
                        "drv": driver,
                        "h": token_hash(token),
                        "by": actor,
                        "now": now,
                        "exp": expires,
                    },
                )
                out.append(IssuedLink(driver, token, expires))
            append_audit(
                conn,
                tenant_id,
                actor=str(actor),
                action="acknowledgement.links_issued",
                subject=f"decision:{decision_id}",
                at=now,
                data={"drivers": drivers, "expires_at": expires.isoformat()},
            )
        return out

    def status(self, tenant_id: UUID, decision_id: UUID) -> list[LinkStatus]:
        with tenant_tx(self.engine, tenant_id) as conn:
            rows = conn.execute(
                text(
                    "SELECT driver_id, created_at, expires_at, acknowledged_at"
                    " FROM acknowledgements WHERE decision_id = :d ORDER BY driver_id"
                ),
                {"d": decision_id},
            ).all()
        return [
            LinkStatus(r.driver_id, r.created_at, r.expires_at, r.acknowledged_at) for r in rows
        ]

    def acknowledge(self, token: str) -> Acknowledgement:
        """The driver's answer. Pressing twice is fine: the first time is kept."""
        if not token.startswith(TOKEN_PREFIX) or len(token) > 100:
            raise NotFound("this link is not valid")
        with system_tx(self.engine) as conn:
            row = conn.execute(
                text("SELECT outcome, acknowledged_at FROM trace_acknowledge(:h)"),
                {"h": token_hash(token)},
            ).one()
        if row.outcome == "unknown":
            raise NotFound("this link is not valid")
        if row.outcome == "expired":
            raise LinkExpired("this link has expired: ask your planner for a new one")
        return Acknowledgement(acknowledged=True, at=row.acknowledged_at)
