"""Job API and worker runtime (PLT-03), network records (PLT-02).

Revision ID: 0002_jobs_api_network
Revises: 0001_platform_base

* `network_records`: one row per network record of a tenant (sites, lanes, vehicles, drivers,
  legs, shipments). `data` follows the WorldSnapshotV2 item schema of its kind and is validated
  by the application before every write; `version` gives optimistic concurrency (If-Match).
  RLS ENABLE + FORCE like every tenant table.
* `trace_claim_job` gains a per-tenant running cap (fairness): a tenant that already has
  `p_tenant_cap` running jobs in the queue is skipped, so one tenant cannot starve the others.
* `trace_requeue_expired` also writes the `job.completed` outbox row when it ends a job.
* `trace_job_stats()` returns job counts per (queue, status) with no tenant identifiers, for
  the metrics endpoint (bounded labels).
"""

from alembic import op

revision = "0002_jobs_api_network"
down_revision = "0001_platform_base"
branch_labels = None
depends_on = None

UPGRADE = """
CREATE TABLE network_records (
    tenant_id uuid NOT NULL REFERENCES organizations(id) ON DELETE CASCADE,
    entity text NOT NULL
        CHECK (entity IN ('sites', 'lanes', 'vehicles', 'drivers', 'legs', 'shipments')),
    record_id text NOT NULL CHECK (record_id ~ '^[A-Za-z0-9][A-Za-z0-9_-]{0,47}$'),
    data jsonb NOT NULL,
    version integer NOT NULL DEFAULT 1 CHECK (version >= 1),
    source text NOT NULL DEFAULT 'manual' CHECK (source IN ('manual', 'import', 'seed')),
    updated_at timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (tenant_id, entity, record_id)
);
ALTER TABLE network_records ENABLE ROW LEVEL SECURITY;
ALTER TABLE network_records FORCE ROW LEVEL SECURITY;
CREATE POLICY tenant_isolation ON network_records
    USING (tenant_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)
    WITH CHECK (tenant_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid);
GRANT SELECT, INSERT, UPDATE, DELETE ON network_records TO trace_app;

-- Running jobs per tenant and queue, for the fairness check at claim time.
CREATE INDEX jobs_running_by_tenant ON jobs (queue, tenant_id) WHERE status = 'running';

DROP FUNCTION trace_claim_job(text, text, integer);
CREATE FUNCTION trace_claim_job(p_queue text, p_worker text, p_lease_seconds integer,
                                p_tenant_cap integer)
RETURNS TABLE (job_id uuid, tenant_id uuid, kind text, payload jsonb, attempt integer,
               max_attempts integer, fencing_token bigint)
LANGUAGE plpgsql SECURITY DEFINER SET search_path = public, pg_temp AS $$
DECLARE
    picked jobs%ROWTYPE;
BEGIN
    -- The cap is checked without locking the counted rows, so concurrent claims can exceed
    -- it by at most (number of workers - 1). It is a fairness bound, not a hard quota.
    SELECT * INTO picked FROM jobs j
     WHERE j.queue = p_queue AND j.status = 'queued' AND j.run_after <= now()
       AND (SELECT count(*) FROM jobs r
             WHERE r.queue = p_queue AND r.tenant_id = j.tenant_id
               AND r.status = 'running') < p_tenant_cap
     ORDER BY j.run_after, j.created_at
     FOR UPDATE SKIP LOCKED
     LIMIT 1;
    IF NOT FOUND THEN
        RETURN;
    END IF;
    UPDATE jobs j SET status = 'running', attempt = j.attempt + 1, lease_owner = p_worker,
           lease_expires_at = now() + make_interval(secs => p_lease_seconds),
           fencing_token = j.fencing_token + 1, started_at = COALESCE(j.started_at, now()),
           last_event_seq = j.last_event_seq + 1
     WHERE j.id = picked.id;
    INSERT INTO job_events (job_id, tenant_id, seq, type, message)
    VALUES (picked.id, picked.tenant_id, picked.last_event_seq + 1, 'STARTED',
            'attempt ' || (picked.attempt + 1));
    RETURN QUERY SELECT j.id, j.tenant_id, j.kind, j.payload, j.attempt, j.max_attempts,
                        j.fencing_token
                   FROM jobs j WHERE j.id = picked.id;
END $$;

CREATE OR REPLACE FUNCTION trace_requeue_expired() RETURNS integer
LANGUAGE plpgsql SECURITY DEFINER SET search_path = public, pg_temp AS $$
DECLARE
    r jobs%ROWTYPE;
    n integer := 0;
BEGIN
    FOR r IN SELECT * FROM jobs WHERE status = 'running' AND lease_expires_at < now()
             FOR UPDATE SKIP LOCKED LOOP
        IF r.cancel_requested THEN
            UPDATE jobs SET status = 'cancelled', finished_at = now(), lease_owner = NULL,
                   lease_expires_at = NULL, last_event_seq = r.last_event_seq + 1 WHERE id = r.id;
            INSERT INTO job_events (job_id, tenant_id, seq, type, message)
            VALUES (r.id, r.tenant_id, r.last_event_seq + 1, 'CANCELLED', 'lease expired');
            INSERT INTO outbox (tenant_id, topic, payload) VALUES (r.tenant_id, 'job.completed',
                jsonb_build_object('job_id', r.id, 'kind', r.kind, 'status', 'cancelled'));
        ELSIF r.attempt < r.max_attempts THEN
            UPDATE jobs SET status = 'queued', lease_owner = NULL, lease_expires_at = NULL,
                   run_after = now() + make_interval(secs => 2 ^ r.attempt),
                   error_code = 'LEASE_EXPIRED', error_message = 'worker lost',
                   last_event_seq = r.last_event_seq + 1 WHERE id = r.id;
            INSERT INTO job_events (job_id, tenant_id, seq, type, message)
            VALUES (r.id, r.tenant_id, r.last_event_seq + 1, 'RETRY_SCHEDULED',
                    'lease expired (worker lost)');
        ELSE
            UPDATE jobs SET status = 'failed', finished_at = now(), lease_owner = NULL,
                   lease_expires_at = NULL, error_code = 'LEASE_EXPIRED',
                   error_message = 'worker lost and no attempts left',
                   last_event_seq = r.last_event_seq + 1 WHERE id = r.id;
            INSERT INTO job_events (job_id, tenant_id, seq, type, message)
            VALUES (r.id, r.tenant_id, r.last_event_seq + 1, 'FAILED', 'lease expired');
            INSERT INTO outbox (tenant_id, topic, payload) VALUES (r.tenant_id, 'job.completed',
                jsonb_build_object('job_id', r.id, 'kind', r.kind, 'status', 'failed'));
        END IF;
        n := n + 1;
    END LOOP;
    RETURN n;
END $$;

CREATE FUNCTION trace_job_stats()
RETURNS TABLE (queue text, status text, jobs bigint, oldest_queued_s double precision)
LANGUAGE sql SECURITY DEFINER STABLE SET search_path = public, pg_temp AS $$
    SELECT j.queue, j.status, count(*),
           max(CASE WHEN j.status = 'queued'
                    THEN extract(epoch FROM now() - j.created_at) END)
      FROM jobs j GROUP BY j.queue, j.status
$$;

REVOKE ALL ON FUNCTION trace_claim_job(text, text, integer, integer), trace_job_stats()
    FROM PUBLIC;
GRANT EXECUTE ON FUNCTION trace_claim_job(text, text, integer, integer), trace_job_stats()
    TO trace_app;
"""

DOWNGRADE = """
DROP FUNCTION IF EXISTS trace_job_stats();
DROP FUNCTION IF EXISTS trace_claim_job(text, text, integer, integer);
CREATE FUNCTION trace_claim_job(p_queue text, p_worker text, p_lease_seconds integer)
RETURNS TABLE (job_id uuid, tenant_id uuid, kind text, payload jsonb, attempt integer,
               fencing_token bigint)
LANGUAGE plpgsql SECURITY DEFINER SET search_path = public, pg_temp AS $$
DECLARE
    picked jobs%ROWTYPE;
BEGIN
    SELECT * INTO picked FROM jobs j
     WHERE j.queue = p_queue AND j.status = 'queued' AND j.run_after <= now()
     ORDER BY j.run_after, j.created_at
     FOR UPDATE SKIP LOCKED
     LIMIT 1;
    IF NOT FOUND THEN
        RETURN;
    END IF;
    UPDATE jobs j SET status = 'running', attempt = j.attempt + 1, lease_owner = p_worker,
           lease_expires_at = now() + make_interval(secs => p_lease_seconds),
           fencing_token = j.fencing_token + 1, started_at = COALESCE(j.started_at, now()),
           last_event_seq = j.last_event_seq + 1
     WHERE j.id = picked.id;
    INSERT INTO job_events (job_id, tenant_id, seq, type, message)
    VALUES (picked.id, picked.tenant_id, picked.last_event_seq + 1, 'STARTED',
            'attempt ' || (picked.attempt + 1));
    RETURN QUERY SELECT j.id, j.tenant_id, j.kind, j.payload, j.attempt, j.fencing_token
                   FROM jobs j WHERE j.id = picked.id;
END $$;
REVOKE ALL ON FUNCTION trace_claim_job(text, text, integer) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION trace_claim_job(text, text, integer) TO trace_app;
DROP INDEX IF EXISTS jobs_running_by_tenant;
DROP TABLE IF EXISTS network_records;
"""


def upgrade() -> None:
    op.execute(UPGRADE)


def downgrade() -> None:
    # trace_requeue_expired keeps its 0002 body (a superset: it also writes the outbox row).
    op.execute(DOWNGRADE)
