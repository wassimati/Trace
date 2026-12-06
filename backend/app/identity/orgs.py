"""Membership grant rules (TEN-03), pure: no storage. The store applies them
(app/platform/identity_store.py).

Escalation rules for PUT membership (security-tenancy.md): a member administrator can only
hand out what they hold themselves.
* every granted permission must be one the caller holds;
* a caller limited to some sites can only grant a subset of those sites (never "all sites");
* a caller with an approval limit can only grant a limit at most as high, in the same currency
  (never "no limit");
* nobody edits their own membership (no self-escalation, no accidental lock-out);
* nobody edits a member who holds a permission the caller lacks (no demoting a stronger admin;
  checked by the store, which reads the current membership).
"""

from __future__ import annotations

from app.api.v2.schemas import MembershipUpsert
from app.domain.v2.tenancy import TenantContext
from app.platform.errors import Forbidden


def check_grant(caller: TenantContext, body: MembershipUpsert) -> None:
    """The escalation rules above; raises Forbidden with what was refused."""
    if body.user_id == caller.user_id:
        raise Forbidden("you cannot change your own membership")
    extra = set(body.permissions) - set(caller.permissions)
    if extra:
        raise Forbidden("you cannot grant permissions you do not hold", permissions=sorted(extra))
    if caller.site_ids is not None:
        if body.site_ids is None:
            raise Forbidden("you can only grant access to your own sites, not to every site")
        outside = set(body.site_ids) - set(caller.site_ids)
        if outside:
            raise Forbidden(
                "you cannot grant sites outside your own scope", site_ids=sorted(outside)
            )
    own = caller.approval_limit
    if own is not None:
        granted = body.approval_limit
        if granted is None:
            raise Forbidden("you cannot grant an unlimited approval limit")
        if granted.currency != own.currency or granted.amount_minor > own.amount_minor:
            raise Forbidden("you cannot grant an approval limit above your own")
