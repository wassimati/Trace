"""TenantContext and permission strings (docs/architecture/security-tenancy.md).

Built by the identity layer for every authenticated request and every job; passed
explicitly to repositories (which also set the PostgreSQL row-level-security context).
The anonymous demo never has a TenantContext.
"""

from __future__ import annotations

from typing import Final
from uuid import UUID

from pydantic import Field

from app.domain.v2.common import EntityId, Money, Permission, V2Model

PERMISSIONS: Final[frozenset[str]] = frozenset(
    {
        "org:read",
        "org:admin",
        "member:admin",
        "network:read",
        "network:write",
        "import:run",
        "snapshot:read",
        "snapshot:activate",
        "incident:report",
        "analysis:run",
        "analysis:read",
        "decision:approve",
        "decision:read",
        "integration:admin",
        "audit:read",
    }
)
"""Closed set. Adding one is a contract change (docs/contracts/CHANGE_PROCESS.md)."""


class TenantContext(V2Model):
    tenant_id: UUID
    user_id: UUID
    membership_id: UUID
    permissions: frozenset[Permission]
    site_ids: frozenset[EntityId] | None = None
    """Sites this member may act on. None = every site of the tenant."""
    approval_limit: Money | None = None
    """Largest plan cost this member may approve. None = may not approve any plan."""
    correlation_id: str = Field(min_length=1, max_length=64)

    def has(self, permission: str) -> bool:
        return permission in self.permissions

    def covers_site(self, site_id: str) -> bool:
        return self.site_ids is None or site_id in self.site_ids

    def may_approve(self, cost: Money) -> bool:
        return (
            self.has("decision:approve")
            and self.approval_limit is not None
            and self.approval_limit.currency == cost.currency
            and cost.amount_minor <= self.approval_limit.amount_minor
        )
