"""IdentityPort: how the platform learns who is calling. Owner: Aya 1 (TEN-02); reviewed by Wassim.

The production adapter (OIDC provider behind a BFF with a secure, HttpOnly, SameSite cookie
session) is TEN-02 and does not exist yet. `DevIdentity` exists for local development and tests
only and refuses to start in any other environment: there is no production auth bypass.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol
from uuid import UUID

from app.domain.v2.common import Money
from app.domain.v2.tenancy import PERMISSIONS, TenantContext
from app.platform.errors import CapabilityUnavailable, Forbidden


@dataclass(frozen=True)
class Principal:
    user_id: UUID
    issuer: str
    subject: str
    display_name: str = ""


@dataclass(frozen=True)
class Membership:
    membership_id: UUID
    tenant_id: UUID
    user_id: UUID
    permissions: frozenset[str]
    site_ids: frozenset[str] | None
    approval_limit: Money | None


class IdentityPort(Protocol):
    def authenticate(self, session_cookie: str | None) -> Principal:
        """Return the principal for a BFF session cookie, or raise Forbidden/Unauthorized."""
        ...


class OidcIdentity:
    """Placeholder for TEN-02. Fails explicitly instead of letting anyone in."""

    def authenticate(self, session_cookie: str | None) -> Principal:
        raise CapabilityUnavailable("OIDC identity is not implemented yet", ticket="TEN-02")


class DevIdentity:
    ALLOWED_ENVIRONMENTS = frozenset({"development", "test"})

    def __init__(self, environment: str, principal: Principal) -> None:
        if environment not in self.ALLOWED_ENVIRONMENTS:
            raise RuntimeError(f"DevIdentity is forbidden in environment {environment!r}")
        self._principal = principal

    def authenticate(self, session_cookie: str | None) -> Principal:
        return self._principal


def tenant_context(
    principal: Principal, membership: Membership, correlation_id: str
) -> TenantContext:
    """Build the TenantContext for one request. The membership must belong to the principal;
    unknown permission strings are rejected (closed set)."""
    if membership.user_id != principal.user_id:
        raise Forbidden("membership does not belong to the caller")
    unknown = membership.permissions - PERMISSIONS
    if unknown:
        raise Forbidden("unknown permissions in membership", permissions=sorted(unknown))
    return TenantContext(
        tenant_id=membership.tenant_id,
        user_id=principal.user_id,
        membership_id=membership.membership_id,
        permissions=membership.permissions,
        site_ids=membership.site_ids,
        approval_limit=membership.approval_limit,
        correlation_id=correlation_id,
    )
