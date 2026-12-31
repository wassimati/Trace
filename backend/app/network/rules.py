"""Site scope and reference rules for network records (TEN-04). Pure: no storage.

Which sites a record belongs to decides who may write it (security-tenancy.md, site scope):
* a site is its own site; a vehicle its `site_id`; a driver its `home_site_id`;
* a lane and a leg belong to their origin (where the work is dispatched from);
* a shipment belongs to the origins of its legs (looked up by the caller).
A member limited to some sites may write a record only if every one of its sites is covered,
before and after the change, so nobody can move a record into or out of someone else's site.
"""

from __future__ import annotations

from collections.abc import Callable, Iterable, Mapping
from typing import Any

from app.domain.v2.tenancy import TenantContext
from app.platform.errors import Forbidden

Data = Mapping[str, Any]


def record_sites(entity: str, data: Data, leg_origin: Callable[[str], str | None]) -> set[str]:
    """The sites a record belongs to. Unknown legs of a shipment give no site."""
    if entity == "sites":
        return {str(data["id"])}
    if entity == "vehicles":
        return {str(data["site_id"])}
    if entity == "drivers":
        return {str(data["home_site_id"])}
    if entity in ("lanes", "legs"):
        return {str(data["origin"])}
    if entity == "shipments":
        return {o for leg in data.get("leg_ids", ()) if (o := leg_origin(str(leg))) is not None}
    return set()


def check_scope(ctx: TenantContext, entity: str, sites: Iterable[str], *, empty_ok: bool) -> None:
    """Forbidden unless the member covers every site. A record with no known site (a shipment
    whose legs do not exist yet) needs an unrestricted member unless `empty_ok`."""
    sites = set(sites)
    if ctx.site_ids is None:
        return
    if not sites and not empty_ok:
        raise Forbidden(
            f"only a member with access to every site can write this {entity} record",
            entity=entity,
        )
    outside = sorted(s for s in sites if not ctx.covers_site(s))
    if outside:
        raise Forbidden("this record belongs to a site outside your scope", site_ids=outside)


def references(entity: str, record_id: str, records: Mapping[str, Iterable[Data]]) -> list[str]:
    """Records that point at (entity, record_id): a delete must not leave them dangling.
    `records` maps each entity to its items' data."""

    def ids(kind: str, keep: Callable[[Data], bool]) -> list[str]:
        return [f"{kind}/{d.get('id', '?')}" for d in records.get(kind, ()) if keep(d)]

    if entity == "sites":
        lanes = [
            f"lanes/{d['origin']}-{d['destination']}"
            for d in records.get("lanes", ())
            if record_id in (d["origin"], d["destination"])
        ]
        return [
            *lanes,
            *ids("vehicles", lambda d: d["site_id"] == record_id),
            *ids("drivers", lambda d: d["home_site_id"] == record_id),
            *ids("legs", lambda d: record_id in (d["origin"], d["destination"])),
        ]
    if entity == "vehicles":
        return ids("legs", lambda d: d["vehicle_id"] == record_id)
    if entity == "drivers":
        return ids("legs", lambda d: d["driver_id"] == record_id)
    if entity == "legs":
        return ids("shipments", lambda d: record_id in d.get("leg_ids", ()))
    return []
