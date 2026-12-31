"""Platform base: tenants, memberships, snapshots, jobs, job events, outbox, audit, LLM quota.

Revision ID: 0001_platform_base
Revises:

Security model (docs/architecture/security-tenancy.md, docs/adr/0006-identity-tenancy-rls.md):
* Tenant tables: ROW LEVEL SECURITY ENABLE + FORCE, one policy on
  current_setting('app.tenant_id', true). Missing context -> NULL -> no rows (fails closed).
* The app role `trace_app` (NOBYPASSRLS, not the owner) gets DML only; the audit log is
  append-only for it (INSERT/SELECT, no UPDATE/DELETE).
* Cross-tenant job claiming and lease recovery go through two SECURITY DEFINER functions owned
  by the migration role (which has BYPASSRLS). They touch only the jobs/job_events tables and
  return the claimed job's tenant id, so the worker can then open a tenant-scoped transaction.
"""

from alembic import op

revision = "0001_platform_base"
down_revision = None
branch_labels = None
depends_on = None

TENANT_TABLES = ("memberships", "snapshots", "jobs", "job_events", "outbox", "audit_log")

SCHEMA = """
CREATE TABLE organizations (
    id uuid PRIMARY KEY,
    name text NOT NULL CHECK (length(name) BETWEEN 1 AND 120),
    created_at timestamptz NOT NULL DEFAULT now()
);
CREATE TABLE users (
    id uuid PRIMARY KEY,
    oidc_issuer text NOT NULL,
    oidc_subject text NOT NULL,
    display_name text NOT NULL DEFAULT '',
    created_at timestamptz NOT NULL DEFAULT now(),
    UNIQUE (oidc_issuer, oidc_subject)
);
CREATE TABLE memberships (
    id uuid PRIMARY KEY,
    tenant_id uuid NOT NULL REFERENCES organizations(id) ON DELETE CASCADE,
    user_id uuid NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    permissions text[] NOT NULL DEFAULT '{}',
    site_ids text[],
    approval_limit_minor bigint CHECK (approval_limit_minor >= 0),
    currency char(3) NOT NULL DEFAULT 'EUR',
    created_at timestamptz NOT NULL DEFAULT now(),
    UNIQUE (tenant_id, user_id)
);
CREATE TABLE snapshots (
    id uuid PRIMARY KEY,
    tenant_id uuid NOT NULL REFERENCES organizations(id) ON DELETE CASCADE,
    snapshot_id text NOT NULL,
    revision integer NOT NULL CHECK (revision >= 1),
    content_hash text NOT NULL CHECK (content_hash ~ '^sha256:[0-9a-f]{64}$'),
    body jsonb NOT NULL,
    active boolean NOT NULL DEFAULT false,
    created_at timestamptz NOT NULL DEFAULT now(),
    UNIQUE (tenant_id, content_hash)
);
CREATE UNIQUE INDEX snapshots_one_active ON snapshots (tenant_id) WHERE active;
CREATE TABLE jobs (
    id uuid PRIMARY KEY,
    tenant_id uuid NOT NULL REFERENCES organizations(id) ON DELETE CASCADE,
    kind text NOT NULL,
    queue text NOT NULL CHECK (queue IN ('cpu', 'io')),
    status text NOT NULL DEFAULT 'queued'
        CHECK (status IN ('queued', 'running', 'succeeded', 'failed', 'cancelled')),
    payload jsonb NOT NULL DEFAULT '{}',
    idempotency_key text NOT NULL,
    attempt integer NOT NULL DEFAULT 0,
    max_attempts integer NOT NULL DEFAULT 3 CHECK (max_attempts BETWEEN 1 AND 5),
    progress real NOT NULL DEFAULT 0 CHECK (progress BETWEEN 0 AND 1),
    cancel_requested boolean NOT NULL DEFAULT false,
    lease_owner text,
    lease_expires_at timestamptz,
    fencing_token bigint NOT NULL DEFAULT 0,
    run_after timestamptz NOT NULL DEFAULT now(),
    created_at timestamptz NOT NULL DEFAULT now(),
    started_at timestamptz,
    finished_at timestamptz,
    error_code text,
    error_message text,
    result jsonb,
    last_event_seq integer NOT NULL DEFAULT 0,
    UNIQUE (tenant_id, idempotency_key)
);
CREATE INDEX jobs_claimable ON jobs (queue, run_after, created_at) WHERE status = 'queued';
CREATE INDEX jobs_leases ON jobs (lease_expires_at) WHERE status = 'running';
CREATE TABLE job_events (
    job_id uuid NOT NULL REFERENCES jobs(id) ON DELETE CASCADE,
    tenant_id uuid NOT NULL REFERENCES organizations(id) ON DELETE CASCADE,
    seq integer NOT NULL CHECK (seq >= 1),
    type text NOT NULL,
    at timestamptz NOT NULL DEFAULT now(),
    progress real,
    message text NOT NULL DEFAULT '',
    PRIMARY KEY (job_id, seq)
);
CREATE TABLE outbox (
    id bigserial PRIMARY KEY,
    tenant_id uuid NOT NULL REFERENCES organizations(id) ON DELETE CASCADE,
    topic text NOT NULL CHECK (topic IN ('snapshot.created', 'incident.reported', 'job.completed',
        'decision.approved', 'plan.invalidated', 'execution.updated')),
    payload jsonb NOT NULL,
    created_at timestamptz NOT NULL DEFAULT now(),
    published_at timestamptz
);
CREATE INDEX outbox_unpublished ON outbox (id) WHERE published_at IS NULL;
CREATE TABLE audit_log (
    id bigserial PRIMARY KEY,
    tenant_id uuid NOT NULL REFERENCES organizations(id) ON DELETE CASCADE,
    actor text NOT NULL,
    action text NOT NULL,
    subject text NOT NULL,
    at timestamptz NOT NULL DEFAULT now(),
    data jsonb NOT NULL DEFAULT '{}',
    prev_hash text,
    hash text NOT NULL
);
CREATE TABLE llm_usage (
    day date NOT NULL,
    scope text NOT NULL,
    used integer NOT NULL DEFAULT 0 CHECK (used >= 0),
    PRIMARY KEY (day, scope)
);

CREATE FUNCTION trace_snapshot_immutable() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    IF NEW.body IS DISTINCT FROM OLD.body OR NEW.content_hash IS DISTINCT FROM OLD.content_hash
       OR NEW.tenant_id IS DISTINCT FROM OLD.tenant_id THEN
        RAISE EXCEPTION 'snapshots are immutable; create a new revision' USING ERRCODE = '55000';
    END IF;
    RETURN NEW;
END $$;
CREATE TRIGGER snapshots_immutable BEFORE UPDATE ON snapshots
    FOR EACH ROW EXECUTE FUNCTION trace_snapshot_immutable();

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

CREATE FUNCTION trace_requeue_expired() RETURNS integer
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
        ELSIF r.attempt < r.max_attempts THEN
            UPDATE jobs SET status = 'queued', lease_owner = NULL, lease_expires_at = NULL,
                   run_after = now() + make_interval(secs => 2 ^ r.attempt),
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
        END IF;
        n := n + 1;
    END LOOP;
    RETURN n;
END $$;
"""

GRANTS = """
DO $$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'trace_app') THEN
        RAISE EXCEPTION 'role trace_app is missing: run ops/postgres/roles.sql as an admin first';
    END IF;
END $$;
GRANT USAGE ON SCHEMA public TO trace_app;
GRANT SELECT ON organizations, users TO trace_app;
GRANT SELECT, INSERT, UPDATE, DELETE ON memberships, snapshots, jobs, job_events, outbox
    TO trace_app;
GRANT SELECT, INSERT ON audit_log TO trace_app;
GRANT SELECT, INSERT, UPDATE ON llm_usage TO trace_app;
GRANT USAGE ON SEQUENCE outbox_id_seq, audit_log_id_seq TO trace_app;
REVOKE ALL ON FUNCTION trace_claim_job(text, text, integer), trace_requeue_expired() FROM PUBLIC;
GRANT EXECUTE ON FUNCTION trace_claim_job(text, text, integer), trace_requeue_expired()
    TO trace_app;
"""


def upgrade() -> None:
    op.execute(SCHEMA)
    for table in TENANT_TABLES:
        op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")
        op.execute(f"ALTER TABLE {table} FORCE ROW LEVEL SECURITY")
        op.execute(
            f"CREATE POLICY tenant_isolation ON {table} "
            "USING (tenant_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid) "
            "WITH CHECK (tenant_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)"
        )
    op.execute(GRANTS)


def downgrade() -> None:
    op.execute(
        "DROP FUNCTION IF EXISTS trace_claim_job(text, text, integer), trace_requeue_expired();"
        "DROP TABLE IF EXISTS llm_usage, audit_log, outbox, job_events, jobs, snapshots,"
        " memberships, users, organizations CASCADE;"
        "DROP FUNCTION IF EXISTS trace_snapshot_immutable();"
    )
