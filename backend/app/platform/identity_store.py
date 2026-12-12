"""Identity storage (TEN-02, TEN-03): users, BFF sessions, organizations and memberships.

Sessions: the browser holds `trace_session=s.<random token>` (HttpOnly, Secure, SameSite=Lax).
The database stores only the token's SHA-256 (`user_sessions.token_hash`), so a leaked table
row cannot be replayed. A session ends at `expires_at` or on logout (`revoked_at`).

Users are provisioned on first login from the provider's (issuer, subject); the display name
follows the provider on each login. TRACE never stores passwords.

Memberships: the grant rules are in app/identity/orgs.py; every change is written to the
tenant's audit chain.
"""

from __future__ import annotations

import hashlib
import secrets
from datetime import UTC, datetime, timedelta
from uuid import UUID

from sqlalchemy import Engine, text

from app.api.v2.schemas import MembershipUpsert, MembershipView, Organization
from app.domain.v2.common import Money
from app.domain.v2.tenancy import PERMISSIONS, TenantContext
from app.identity.orgs import check_grant
from app.identity.port import Principal
from app.platform.audit import append_audit
from app.platform.db import system_tx, tenant_tx
from app.platform.errors import Forbidden, NotFound
from app.platform.ids import new_id

SESSION_PREFIX = "s."


def token_hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


class UserStore:
    def __init__(self, engine: Engine) -> None:
        self.engine = engine

    def provision(self, issuer: str, subject: str, display_name: str) -> UUID:
        """The TRACE user for a provider identity: created on first login, else updated."""
        with system_tx(self.engine) as conn:
            row = conn.execute(
                text(
                    "INSERT INTO users (id, oidc_issuer, oidc_subject, display_name)"
                    " VALUES (:id, :iss, :sub, :name)"
                    " ON CONFLICT (oidc_issuer, oidc_subject)"
                    " DO UPDATE SET display_name = EXCLUDED.display_name RETURNING id"
                ),
                {"id": new_id(), "iss": issuer, "sub": subject, "name": display_name[:120]},
            ).one()
        return row.id

    def display_name(self, user_id: UUID) -> str:
        with system_tx(self.engine) as conn:
            row = conn.execute(
                text("SELECT display_name FROM users WHERE id = :u"), {"u": user_id}
            ).first()
        return row.display_name if row else ""


class SessionStore:
    def __init__(self, engine: Engine) -> None:
        self.engine = engine

    def create(self, user_id: UUID, hours: float) -> str:
        token = SESSION_PREFIX + secrets.token_urlsafe(32)
        now = datetime.now(UTC)
        with system_tx(self.engine) as conn:
            conn.execute(
                text(
                    "INSERT INTO user_sessions (token_hash, user_id, created_at, expires_at)"
                    " VALUES (:h, :u, :now, :exp)"
                ),
                {
                    "h": token_hash(token),
                    "u": user_id,
                    "now": now,
                    "exp": now + timedelta(hours=hours),
                },
            )
        return token

    def principal(self, token: str) -> Principal | None:
        """The live session's user, or None (unknown, expired or revoked)."""
        if not token.startswith(SESSION_PREFIX):
            return None
        with system_tx(self.engine) as conn:
            row = conn.execute(
                text(
                    "SELECT u.id, u.oidc_issuer, u.oidc_subject, u.display_name"
                    " FROM user_sessions s JOIN users u ON u.id = s.user_id"
                    " WHERE s.token_hash = :h AND s.revoked_at IS NULL AND s.expires_at > now()"
                ),
                {"h": token_hash(token)},
            ).first()
        if row is None:
            return None
        return Principal(row.id, row.oidc_issuer, row.oidc_subject, row.display_name)

    def revoke(self, token: str) -> None:
        with system_tx(self.engine) as conn:
            conn.execute(
                text(
                    "UPDATE user_sessions SET revoked_at = now()"
                    " WHERE token_hash = :h AND revoked_at IS NULL"
                ),
                {"h": token_hash(token)},
            )


def _money(minor: int | None, currency: str) -> Money | None:
    return None if minor is None else Money(amount_minor=minor, currency=currency.strip())


def _refuse_stronger_member(caller: TenantContext, current) -> None:
    """No demoting a member whose access reaches beyond the caller's (app/identity/orgs.py):
    a permission the caller lacks, sites outside the caller's scope, or a higher approval limit.
    Without this an admin limited to some sites, or with a lower limit, could cut back a member
    with the same permissions but wider access (TEN-02 review, M-1)."""
    stronger = set(current.permissions) - set(caller.permissions)
    if stronger:
        raise Forbidden(
            "this member holds permissions you do not have", permissions=sorted(stronger)
        )
    if caller.site_ids is not None and (
        current.site_ids is None or not set(current.site_ids) <= set(caller.site_ids)
    ):
        raise Forbidden("this member has access to sites outside your scope")
    if current.approval_limit_minor is not None:
        own = caller.approval_limit
        if (
            own is None
            or own.currency != current.currency.strip()
            or current.approval_limit_minor > own.amount_minor
        ):
            raise Forbidden("this member may approve more than you may")


def _view(row) -> MembershipView:
    return MembershipView(
        membership_id=row.membership_id,
        org_id=row.tenant_id,
        user_id=row.user_id,
        permissions=sorted(row.permissions),
        site_ids=None if row.site_ids is None else sorted(row.site_ids),
        approval_limit=_money(row.approval_limit_minor, row.currency),
        display_name=getattr(row, "display_name", None) or None,
    )


class OrgStore:
    def __init__(self, engine: Engine) -> None:
        self.engine = engine

    # ------------------------------------------------------------------ the caller's own
    def my_memberships(self, user_id: UUID) -> list[tuple[MembershipView, Organization]]:
        with system_tx(self.engine) as conn:
            rows = conn.execute(
                text("SELECT * FROM trace_user_memberships(:u)"), {"u": user_id}
            ).all()
        out = []
        for r in rows:
            view = MembershipView(
                membership_id=r.membership_id,
                org_id=r.tenant_id,
                user_id=user_id,
                permissions=sorted(r.permissions),
                site_ids=None if r.site_ids is None else sorted(r.site_ids),
                approval_limit=_money(r.approval_limit_minor, r.currency),
            )
            out.append(
                (
                    view,
                    Organization(org_id=r.tenant_id, name=r.org_name, created_at=r.org_created_at),
                )
            )
        return out

    def create(
        self,
        user_id: UUID,
        name: str,
        *,
        approval_limit_minor: int | None = None,
        currency: str = "EUR",
    ) -> Organization:
        """A new organization; its creator becomes a member with every permission and the
        deployment's explicit creator approval limit (None = may not approve, issue #40)."""
        org_id = new_id()
        now = datetime.now(UTC)
        with system_tx(self.engine) as conn:
            conn.execute(
                text("INSERT INTO organizations (id, name, created_at) VALUES (:id, :name, :at)"),
                {"id": org_id, "name": name, "at": now},
            )
        with tenant_tx(self.engine, org_id) as conn:
            conn.execute(
                text(
                    "INSERT INTO memberships (id, tenant_id, user_id, permissions,"
                    " approval_limit_minor, currency) VALUES (:id, :t, :u, :p, :lim, :cur)"
                ),
                {
                    "id": new_id(),
                    "t": org_id,
                    "u": user_id,
                    "p": sorted(PERMISSIONS),
                    "lim": approval_limit_minor,
                    "cur": currency,
                },
            )
            append_audit(
                conn,
                org_id,
                actor=str(user_id),
                action="org.created",
                subject=f"org:{org_id}",
                at=now,
                data={"name": name, "creator_approval_limit_minor": approval_limit_minor},
            )
        return Organization(org_id=org_id, name=name, created_at=now)

    # ------------------------------------------------------------------ administration
    def list_members(self, tenant_id: UUID) -> list[MembershipView]:
        with tenant_tx(self.engine, tenant_id) as conn:
            rows = conn.execute(
                text(
                    "SELECT m.id AS membership_id, m.tenant_id, m.user_id, m.permissions,"
                    " m.site_ids, m.approval_limit_minor, m.currency, u.display_name"
                    " FROM memberships m LEFT JOIN users u ON u.id = m.user_id"
                    " ORDER BY m.created_at DESC, m.id DESC LIMIT 500"
                )
            ).all()
        return [_view(r) for r in rows]

    def upsert(self, caller: TenantContext, body: MembershipUpsert) -> tuple[MembershipView, bool]:
        """Creates or replaces one membership; returns (view, created)."""
        check_grant(caller, body)
        with system_tx(self.engine) as conn:
            if (
                conn.execute(text("SELECT 1 FROM users WHERE id = :u"), {"u": body.user_id}).first()
                is None
            ):
                raise NotFound("user not found")
        now = datetime.now(UTC)
        limit = body.approval_limit
        with tenant_tx(self.engine, caller.tenant_id) as conn:
            current = conn.execute(
                text(
                    "SELECT permissions, site_ids, approval_limit_minor, currency"
                    " FROM memberships WHERE user_id = :u FOR UPDATE"
                ),
                {"u": body.user_id},
            ).first()
            if current is not None:
                _refuse_stronger_member(caller, current)
            row = conn.execute(
                text(
                    "INSERT INTO memberships (id, tenant_id, user_id, permissions, site_ids,"
                    " approval_limit_minor, currency)"
                    " VALUES (:id, :t, :u, :p, :s, :lim, :cur)"
                    " ON CONFLICT (tenant_id, user_id) DO UPDATE SET"
                    " permissions = EXCLUDED.permissions, site_ids = EXCLUDED.site_ids,"
                    " approval_limit_minor = EXCLUDED.approval_limit_minor,"
                    " currency = EXCLUDED.currency"
                    " RETURNING id AS membership_id, tenant_id, user_id, permissions, site_ids,"
                    " approval_limit_minor, currency"
                ),
                {
                    "id": new_id(),
                    "t": caller.tenant_id,
                    "u": body.user_id,
                    "p": sorted(set(body.permissions)),
                    "s": None if body.site_ids is None else sorted(set(body.site_ids)),
                    "lim": None if limit is None else limit.amount_minor,
                    "cur": "EUR" if limit is None else limit.currency,
                },
            ).one()
            view = _view(row)
            append_audit(
                conn,
                caller.tenant_id,
                actor=str(caller.user_id),
                action="membership.created" if current is None else "membership.updated",
                subject=f"user:{body.user_id}",
                at=now,
                data=view.model_dump(mode="json", exclude={"membership_id", "org_id"}),
            )
        return view, current is None
