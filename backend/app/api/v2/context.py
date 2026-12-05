"""Request context for tenant-scoped /api/v2 endpoints (PLT-03): who is calling, for which
organization, with which permissions. Interim seam until TEN-02 (Aya 1) delivers the OIDC/BFF
identity adapter; only `identity_for` changes then.

Resolution, per request:
1. Identity: the `trace_session` cookie goes to an IdentityPort. Production uses OidcIdentity,
   which answers 501 (TEN-02) until it exists. Development/test may enable `DevCookieIdentity`
   (TRACE_DEV_AUTH=true): a TEST-ONLY adapter that reads `dev.<user uuid>` from the cookie.
   No header and no query parameter can choose an identity or a tenant.
2. Tenant: `org_id` from the path is only a *claim*. The caller's membership in it is loaded
   inside `tenant_tx(org_id)` (RLS) and must exist; otherwise 404, so a stranger cannot learn
   whether an organization exists.
3. Permission: the endpoint's permission (and the job kind's) must be in the membership
   (403). The TenantContext then carries the tenant for every repository call.

SQLAlchemy and psycopg belong to the optional `platform` dependency group; the demo app is
installed without it. They are imported on first use, so the app (and OpenAPI export) starts
without them, and the endpoints answer 503 when the group is missing.
"""

from __future__ import annotations

from dataclasses import dataclass
from functools import lru_cache
from typing import TYPE_CHECKING, Annotated, Any
from uuid import UUID

from fastapi import Depends, Path, Request

from app.config import Settings, get_settings
from app.domain.v2.common import Money
from app.domain.v2.tenancy import TenantContext
from app.identity.port import (
    DevIdentity,
    IdentityPort,
    Membership,
    OidcIdentity,
    Principal,
    tenant_context,
)
from app.platform.errors import CapabilityDisabled, Forbidden, NotFound, Unauthorized
from app.platform.ids import current_correlation_id, new_id

if TYPE_CHECKING:
    from sqlalchemy import Engine

SESSION_COOKIE = "trace_session"
DEV_PREFIX = "dev."


class DevCookieIdentity:
    """TEST/DEV ONLY. The cookie value `dev.<user uuid>` names the user; there is no secret.
    Wraps Aya 1's DevIdentity, which refuses to exist outside development/test."""

    def __init__(self, environment: str) -> None:
        self.environment = environment
        DevIdentity(environment, Principal(new_id(), "trace-dev", "probe"))  # guard

    def authenticate(self, session_cookie: str | None) -> Principal:
        if not session_cookie or not session_cookie.startswith(DEV_PREFIX):
            raise Unauthorized("no session")
        try:
            user_id = UUID(session_cookie[len(DEV_PREFIX) :])
        except ValueError:
            raise Unauthorized("invalid session") from None
        principal = Principal(user_id, "trace-dev", str(user_id))
        return DevIdentity(self.environment, principal).authenticate(session_cookie)


def identity_for(settings: Settings) -> IdentityPort:
    if settings.trace_dev_auth:
        if settings.trace_env not in DevIdentity.ALLOWED_ENVIRONMENTS:
            raise RuntimeError("TRACE_DEV_AUTH is forbidden outside development/test")
        return DevCookieIdentity(settings.trace_env)
    return OidcIdentity()


@lru_cache(maxsize=4)
def _engine(url: str) -> Engine:
    from app.platform.db import make_engine

    return make_engine(url, pool_size=10)


def platform_engine(settings: Annotated[Settings, Depends(get_settings)]) -> Any:
    """The app-role engine. Typed Any: FastAPI evaluates dependency annotations at runtime and
    SQLAlchemy may not be installed (demo image)."""
    if not settings.trace_feature_api_v2:
        raise CapabilityDisabled("API v2 is disabled in this deployment.")
    if settings.trace_database_url is None:
        raise CapabilityDisabled("the platform database is not configured (TRACE_DATABASE_URL)")
    try:
        return _engine(settings.trace_database_url.get_secret_value())
    except ImportError:
        raise CapabilityDisabled(
            "platform dependencies are not installed (uv sync --group platform)"
        ) from None


def load_membership(engine: Engine, org_id: UUID, user_id: UUID) -> Membership | None:
    from sqlalchemy import text

    from app.platform.db import tenant_tx

    with tenant_tx(engine, org_id) as conn:
        row = conn.execute(
            text(
                "SELECT id, tenant_id, user_id, permissions, site_ids, approval_limit_minor,"
                " currency FROM memberships WHERE user_id = :u"
            ),
            {"u": user_id},
        ).first()
    if row is None:
        return None
    return Membership(
        membership_id=row.id,
        tenant_id=row.tenant_id,
        user_id=row.user_id,
        permissions=frozenset(row.permissions),
        site_ids=frozenset(row.site_ids) if row.site_ids is not None else None,
        approval_limit=None
        if row.approval_limit_minor is None
        else Money(amount_minor=row.approval_limit_minor, currency=row.currency.strip()),
    )


@dataclass(frozen=True)
class RequestContext:
    tenant: TenantContext
    engine: Engine
    settings: Settings

    @property
    def tenant_id(self) -> UUID:
        return self.tenant.tenant_id

    def require(self, permission: str) -> None:
        if not self.tenant.has(permission):
            raise Forbidden("missing permission", permission=permission)


def requires(permission: str):
    """FastAPI dependency: an authenticated member of `org_id` holding `permission`."""

    def dependency(
        request: Request,
        org_id: Annotated[str, Path()],
        settings: Annotated[Settings, Depends(get_settings)],
        engine: Annotated[Any, Depends(platform_engine)],
    ) -> RequestContext:
        principal = identity_for(settings).authenticate(request.cookies.get(SESSION_COOKIE))
        try:
            tenant_id = UUID(org_id)
        except ValueError:
            raise NotFound("organization not found") from None
        membership = load_membership(engine, tenant_id, principal.user_id)
        if membership is None:
            raise NotFound("organization not found")
        ctx = tenant_context(principal, membership, current_correlation_id() or "c-unknown")
        result = RequestContext(ctx, engine, settings)
        result.require(permission)
        return result

    return dependency
