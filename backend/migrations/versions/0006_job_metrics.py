"""Per-kind and lease job metrics for the scrape (PLT-06).

`trace_app` cannot count jobs across tenants (forced RLS). Like `trace_job_stats()` (0002), this
SECURITY DEFINER function, owned by the migration role, returns aggregate counts only: no tenant,
job or user identifiers. Columns: queue, kind, status, jobs, age of the oldest queued job, time the
oldest claimable job has waited since it became claimable, and running jobs whose lease expired.
`JobStore.queue_metrics()` uses it when `trace_app` may execute it and falls back to
`trace_job_stats()` otherwise. It scans `jobs` on each scrape (see docs/observability/METRICS.md).
"""

from __future__ import annotations

from alembic import op

revision = "0006_job_metrics"
down_revision = "0005_outbox_relay"
branch_labels = None
depends_on = None

UPGRADE = """
CREATE FUNCTION trace_job_metrics()
RETURNS TABLE (queue text, kind text, status text, jobs bigint,
               oldest_queued_s double precision, oldest_ready_s double precision,
               expired_leases bigint)
LANGUAGE sql SECURITY DEFINER STABLE SET search_path = public, pg_temp AS $$
    SELECT j.queue, j.kind, j.status, count(*),
           max(CASE WHEN j.status = 'queued'
                    THEN extract(epoch FROM now() - j.created_at) END),
           max(CASE WHEN j.status = 'queued' AND j.run_after <= now()
                    THEN extract(epoch FROM now() - GREATEST(j.created_at, j.run_after)) END),
           count(*) FILTER (WHERE j.status = 'running' AND j.lease_expires_at < now())
      FROM jobs j GROUP BY j.queue, j.kind, j.status
$$;
REVOKE ALL ON FUNCTION trace_job_metrics() FROM PUBLIC;
GRANT EXECUTE ON FUNCTION trace_job_metrics() TO trace_app;
"""

DOWNGRADE = "DROP FUNCTION IF EXISTS trace_job_metrics();"


def upgrade() -> None:
    op.execute(UPGRADE)


def downgrade() -> None:
    op.execute(DOWNGRADE)
