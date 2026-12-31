"""Imports and snapshot activation (TEN-05, TEN-06, Aya 1).

* POST /imports: the request body is the file. `application/json` = a whole WorldSnapshotV2
  document; `text/csv` = one kind of record, named by `?entity=`. Validation runs as an
  `import.validate` job (202 with the job; poll GET /jobs/{job_id} or its events). Uploading
  the same file again returns the same job (the default idempotency key is the file's hash).
* GET /imports/{import_id}/report: the ImportValidationReport once the job has finished.
* POST /snapshots:validate: validate a document now, store nothing.
* POST /snapshots/{snapshot_uuid}/activate: make a stored snapshot the active one. Only valid
  snapshots are ever stored; the body is validated again before activation all the same.
  Emits `snapshot.created` (activated = true); activating the active one changes nothing.
"""

from __future__ import annotations

import hashlib
import json
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Header, Query, Request, Response

from app.api.v2 import catalog
from app.api.v2.context import RequestContext, requires
from app.api.v2.jobs_api import _endpoint, _route_args, _summary, _uuid
from app.api.v2.schemas import ImportView, NetworkEntity, SnapshotSummary
from app.domain.v2.integrations import ImportValidationReport
from app.domain.v2.jobs import JobKind, JobRequest, JobStatus
from app.domain.v2.snapshot import WorldSnapshotV2
from app.platform.errors import Conflict, NotFound, TraceDomainError

MAX_BYTES = 2_000_000


class PayloadTooLarge(TraceDomainError):
    status, code = 413, "PAYLOAD_TOO_LARGE"


class UnsupportedMediaType(TraceDomainError):
    status, code = 415, "UNSUPPORTED_MEDIA_TYPE"


class InvalidUpload(TraceDomainError):
    status, code = 422, "VALIDATION_ERROR"


class SnapshotInvalid(Conflict):
    code = "SNAPSHOT_INVALID"


UPLOAD_BODY = {
    "requestBody": {
        "required": True,
        "content": {
            "application/json": {"schema": {"$ref": "#/components/schemas/WorldSnapshotV2"}},
            "text/csv": {"schema": {"type": "string"}},
        },
    }
}


def build_imports_router() -> APIRouter:
    router = APIRouter()
    org = catalog.ORG

    upload = _endpoint("POST", org + "/imports")

    @router.post(
        upload.path,
        openapi_extra=UPLOAD_BODY,
        **_route_args(
            upload,
            "Body = the file: JSON (whole network) or CSV (one kind, `?entity=`). Max 2 MB. "
            "Returns the validation job; the same file again returns the same job.",
            replay=True,
        ),
    )
    async def create_import(
        request: Request,
        response: Response,
        ctx: Annotated[RequestContext, Depends(requires("import:run"))],
        entity: Annotated[NetworkEntity | None, Query()] = None,
        idempotency_key: Annotated[
            str | None, Header(alias="Idempotency-Key", min_length=8, max_length=80)
        ] = None,
    ) -> ImportView:
        from starlette.concurrency import run_in_threadpool

        from app.jobs.store import JobStore

        if int(request.headers.get("content-length") or 0) > MAX_BYTES:
            raise PayloadTooLarge("the file is larger than 2 MB")
        raw = await request.body()
        if len(raw) > MAX_BYTES:
            raise PayloadTooLarge("the file is larger than 2 MB")
        media = request.headers.get("content-type", "").split(";")[0].strip().lower()
        if media == "application/json":
            try:
                document = json.loads(raw)
            except ValueError:
                raise InvalidUpload("the file is not valid JSON") from None
            if not isinstance(document, dict):
                raise InvalidUpload("the JSON file must be one snapshot object")
            payload = {"format": "json", "document": document}
        elif media in ("text/csv", "application/csv"):
            if entity is None:
                raise InvalidUpload("a CSV file needs ?entity= (sites, vehicles, ...)")
            try:
                content = raw.decode("utf-8")
            except UnicodeDecodeError:
                raise InvalidUpload("the CSV file must be UTF-8") from None
            payload = {"format": "csv", "entity": entity.value, "csv": content}
        else:
            raise UnsupportedMediaType("send the file as application/json or text/csv")
        key = (
            idempotency_key
            or "import:"
            + hashlib.sha256(raw + (entity.value if entity else "").encode()).hexdigest()[:40]
        )
        job_request = JobRequest(kind=JobKind.IMPORT_VALIDATE, idempotency_key=key, payload=payload)
        job, created = await run_in_threadpool(
            JobStore(ctx.engine).enqueue,
            ctx.tenant_id,
            job_request,
            max_active=ctx.settings.trace_job_max_active_per_tenant,
        )
        response.status_code = 202 if created else 200
        return ImportView(import_id=job.job_id, job=job, format=payload["format"])

    report = _endpoint("GET", org + "/imports/{import_id}/report")

    @router.get(
        report.path,
        **_route_args(report, "404 until the validation job has finished."),
    )
    def import_report(
        import_id: str, ctx: Annotated[RequestContext, Depends(requires("import:run"))]
    ) -> ImportValidationReport:
        from app.jobs.store import JobStore

        job = JobStore(ctx.engine).get(ctx.tenant_id, _uuid(import_id, "import"))
        if job is None or job.kind != JobKind.IMPORT_VALIDATE:
            raise NotFound("import not found")
        if job.status == JobStatus.FAILED:
            raise InvalidUpload(
                job.error_message or "the import could not be read", reason=job.error_code
            )
        if job.status != JobStatus.SUCCEEDED or not job.result:
            raise NotFound("the report is not ready yet", status=job.status.value)
        return ImportValidationReport.model_validate(job.result["report"])

    check = _endpoint("POST", org + "/snapshots:validate")

    @router.post(check.path, **_route_args(check, "Stores nothing."))
    def validate_document(
        body: WorldSnapshotV2,
        ctx: Annotated[RequestContext, Depends(requires("import:run"))],
    ) -> ImportValidationReport:
        from app.domain.v2.validation import validate_snapshot

        document = body.model_dump(mode="json") | {"tenant_id": str(ctx.tenant_id)}
        return validate_snapshot(document)

    activate = _endpoint("POST", org + "/snapshots/{snapshot_uuid}/activate")

    @router.post(
        activate.path,
        **_route_args(activate, "Re-validates the stored snapshot; emits snapshot.created."),
    )
    def activate_snapshot(
        snapshot_uuid: str,
        ctx: Annotated[RequestContext, Depends(requires("snapshot:activate"))],
    ) -> SnapshotSummary:
        from app.domain.v2.validation import validate_snapshot
        from app.platform.snapshot_store import SnapshotStore

        store = SnapshotStore(ctx.engine)
        target: UUID = _uuid(snapshot_uuid, "snapshot")
        snapshot = store.get(ctx.tenant_id, target)
        if snapshot is None:
            raise NotFound("snapshot not found")
        checked = validate_snapshot(snapshot)
        if not checked.valid:
            raise SnapshotInvalid(
                "this snapshot does not pass validation and cannot be activated",
                errors=checked.errors,
            )
        return _summary(store.activate(ctx.tenant_id, target))

    return router
