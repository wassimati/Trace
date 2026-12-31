"""Network records CRUD (TEN-04, Aya 1): list, create, replace (If-Match), delete.

Storage is Wassim's `NetworkStore` (PLT-02): validation against the snapshot item models and
compare-and-set on `version`. This layer adds the API rules:
* site scope: a member limited to some sites writes only records of those sites, before and
  after the change (app/network/rules.py);
* optimistic concurrency: PUT needs `If-Match: <version>`; a stale version answers 412
  PRECONDITION_FAILED with the current version. DELETE takes the same header; a stale version
  there answers 409 VERSION_MISMATCH (the catalog's DELETE errors);
* references: a record still used by others (a site with vehicles, a leg in a shipment)
  cannot be deleted (409 REFERENCED, with the referring records).
Cross-record consistency is checked when a snapshot is compiled, not on each edit.
"""

from __future__ import annotations

from typing import Annotated, Any

from fastapi import APIRouter, Depends, Header, Path, Query, Response

from app.api.v2 import catalog
from app.api.v2.context import RequestContext, requires
from app.api.v2.jobs_api import _endpoint, _route_args
from app.api.v2.schemas import NetworkEntity, NetworkRecord, Page
from app.platform.errors import Conflict, NotFound, TraceDomainError

RecordId = Annotated[
    str, Path(min_length=1, max_length=64, pattern=r"^[A-Za-z0-9][A-Za-z0-9._:-]*$")
]
IfMatch = Annotated[str, Header(alias="If-Match", min_length=1, max_length=20)]
PAGE_MAX = 500


class PreconditionFailed(TraceDomainError):
    status, code = 412, "PRECONDITION_FAILED"


class Referenced(Conflict):
    code = "REFERENCED"


def _version(if_match: str) -> int:
    """`If-Match: 3`, `"3"` or `W/"3"` -> 3."""
    raw = if_match.strip().removeprefix("W/").strip('"')
    if not raw.isdigit():
        raise PreconditionFailed("If-Match must be the record version, e.g. If-Match: 3")
    return int(raw)


def _view(record) -> NetworkRecord:
    return NetworkRecord(
        id=record.record_id, entity=record.entity, data=record.data, version=record.version
    )


def _all(store, tenant_id, entity: str) -> list:
    out, after = [], None
    while True:
        page = store.list(tenant_id, entity, after=after, limit=PAGE_MAX)
        out += page
        if len(page) < PAGE_MAX:
            return out
        after = page[-1].record_id


class _Scope:
    """Site scope checks for one request (leg origins are looked up once, lazily)."""

    def __init__(self, ctx: RequestContext) -> None:
        from app.platform.network_store import NetworkStore

        self.ctx, self.store = ctx, NetworkStore(ctx.engine)
        self._legs: dict[str, str] | None = None

    def _leg_origin(self, leg_id: str) -> str | None:
        if self._legs is None:
            self._legs = {
                r.record_id: r.data["origin"] for r in _all(self.store, self.ctx.tenant_id, "legs")
            }
        return self._legs.get(leg_id)

    def check(self, entity: str, data: dict[str, Any]) -> None:
        from app.network.rules import check_scope, record_sites

        if self.ctx.tenant.site_ids is None:
            return
        sites = record_sites(entity, data, self._leg_origin)
        check_scope(self.ctx.tenant, entity, sites, empty_ok=False)


def build_network_router() -> APIRouter:
    router = APIRouter()
    path = catalog.ORG + "/network/{entity}"

    listing = _endpoint("GET", path)

    @router.get(listing.path, **_route_args(listing, "Ordered by id; `cursor` is the last id."))
    def list_records(
        entity: NetworkEntity,
        ctx: Annotated[RequestContext, Depends(requires("network:read"))],
        cursor: Annotated[str | None, Query(max_length=64)] = None,
        limit: Annotated[int, Query(ge=1, le=PAGE_MAX)] = 100,
    ) -> Page[NetworkRecord]:
        from app.platform.network_store import NetworkStore

        rows = NetworkStore(ctx.engine).list(ctx.tenant_id, entity.value, after=cursor, limit=limit)
        nxt = rows[-1].record_id if len(rows) == limit else None
        return Page[NetworkRecord](items=[_view(r) for r in rows], next_cursor=nxt)

    create = _endpoint("POST", path)

    @router.post(
        create.path,
        **_route_args(create, "`id` is the record id; `version` is ignored (starts at 1)."),
    )
    def create_record(
        entity: NetworkEntity,
        body: NetworkRecord,
        response: Response,
        ctx: Annotated[RequestContext, Depends(requires("network:write"))],
    ) -> NetworkRecord:
        from app.platform.network_store import normalise

        if body.entity != entity:
            raise PreconditionMismatch("body.entity must match the path")
        clean = normalise(entity.value, body.id, body.data)
        scope = _Scope(ctx)
        scope.check(entity.value, clean)
        record = scope.store.create(ctx.tenant_id, entity.value, body.id, clean)
        response.headers["ETag"] = f'"{record.version}"'
        return _view(record)

    replace = _endpoint("PUT", path + "/{record_id}")

    @router.put(
        replace.path,
        **_route_args(replace, "Send the version you read in `If-Match`; 412 if it changed."),
    )
    def replace_record(
        entity: NetworkEntity,
        record_id: RecordId,
        body: NetworkRecord,
        if_match: IfMatch,
        response: Response,
        ctx: Annotated[RequestContext, Depends(requires("network:write"))],
    ) -> NetworkRecord:
        from app.platform.network_store import VersionMismatch, normalise

        if body.entity != entity or body.id != record_id:
            raise PreconditionMismatch("body.entity and body.id must match the path")
        expected = _version(if_match)
        scope = _Scope(ctx)
        current = scope.store.get(ctx.tenant_id, entity.value, record_id)
        if current is None:
            raise NotFound(f"{entity.value} record {record_id} not found")
        clean = normalise(entity.value, record_id, body.data)
        scope.check(entity.value, current.data)  # may not take a record from another site
        scope.check(entity.value, clean)  # nor move one into it
        try:
            record = scope.store.replace(
                ctx.tenant_id, entity.value, record_id, clean, expected_version=expected
            )
        except VersionMismatch as exc:
            raise PreconditionFailed(
                f"{entity.value} record {record_id} changed since you read it: reload and retry",
                **exc.details,
            ) from None
        response.headers["ETag"] = f'"{record.version}"'
        return _view(record)

    delete = _endpoint("DELETE", path + "/{record_id}")

    @router.delete(
        delete.path,
        **_route_args(delete, "`If-Match` with the version you read; 409 if it changed."),
    )
    def delete_record(
        entity: NetworkEntity,
        record_id: RecordId,
        if_match: IfMatch,
        ctx: Annotated[RequestContext, Depends(requires("network:write"))],
    ) -> Response:
        from app.network.rules import references

        expected = _version(if_match)
        scope = _Scope(ctx)
        current = scope.store.get(ctx.tenant_id, entity.value, record_id)
        if current is None:
            raise NotFound(f"{entity.value} record {record_id} not found")
        scope.check(entity.value, current.data)
        kinds = {
            "sites": ("lanes", "vehicles", "drivers", "legs"),
            "vehicles": ("legs",),
            "drivers": ("legs",),
            "legs": ("shipments",),
        }.get(entity.value, ())
        records = {k: [r.data for r in _all(scope.store, ctx.tenant_id, k)] for k in kinds}
        used_by = references(entity.value, record_id, records)
        if used_by:
            raise Referenced(
                f"{entity.value} record {record_id} is still used by other records",
                used_by=used_by[:20],
            )
        scope.store.delete(ctx.tenant_id, entity.value, record_id, expected_version=expected)
        return Response(status_code=204)

    return router


class PreconditionMismatch(TraceDomainError):
    status, code = 422, "PATH_MISMATCH"
