"""`snapshot.compile` job handler (PLT-02): network records -> validated immutable snapshot.

Result (schema `snapshot.compile/1`):
    {"schema", "valid", "created", "snapshot_uuid", "content_hash", "report"}
An invalid network is a normal outcome, not a job failure: the job succeeds with
`valid = false` and the full ImportValidationReport (every issue with its stable code), so the
UI can show it row by row. Nothing is stored in that case.

Retry safety: the compile is deterministic and content-addressed. If a worker dies after the
snapshot was stored but before the job was marked succeeded, the retry finds the same hash
and returns `created = false`; it never creates a duplicate.
"""

from __future__ import annotations

from typing import Any

from app.domain.v2.jobs import JobKind
from app.jobs.handlers import JobContext, JobSpec, PermanentError, register
from app.platform.snapshot_store import CompileJob, NoBaseline, SnapshotStore


def compile_snapshot(ctx: JobContext, payload: CompileJob) -> dict[str, Any]:
    if ctx.engine is None:
        raise PermanentError("NO_DATABASE", "snapshot.compile needs the platform database")
    ctx.progress(0.1, "reading network records")
    try:
        outcome = SnapshotStore(ctx.engine).compile(ctx.tenant_id, payload.settings)
    except NoBaseline as exc:
        raise PermanentError(exc.code, exc.message) from None
    ctx.progress(0.9, "validated" if outcome.report.valid else "validation failed")
    snap = outcome.snapshot
    return {
        "schema": "snapshot.compile/1",
        "valid": outcome.report.valid,
        "created": outcome.created,
        "snapshot_uuid": str(snap.snapshot_uuid) if snap else None,
        "content_hash": snap.content_hash if snap else None,
        "report": outcome.report.model_dump(mode="json"),
    }


register(
    JobSpec(
        JobKind.SNAPSHOT_COMPILE,
        CompileJob,
        compile_snapshot,
        permission="snapshot:activate",
        timeout_s=300,
    )
)
