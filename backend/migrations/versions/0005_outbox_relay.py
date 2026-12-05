"""Transactional outbox relay with idempotent consumers (PLT-04).

Revision ID: 0005_outbox_relay
Revises: 0004_decisions

* `outbox` gains the relay state. One row is in exactly one state:
  pending (`published_at` and `failed_at` NULL), published (`published_at` set) or failed,
  the dead letter (`failed_at` set, kept for the operator). `attempts` counts claims,
  `next_attempt_at` carries the retry backoff, `lease_owner`/`lease_expires_at`/`claim_token`
  are the relay lease: `claim_token` increases on every claim, and the relay marks a row only
  while its token is still the row's (fencing), so a relay whose lease expired and whose row
  was re-claimed writes nothing. `last_error` holds `<consumer>:<CODE>` only, never exception
  text.
* `event_id` (uuid, unique) identifies the event for consumer deduplication. A producer may
  put its own id in `payload.event_id` (decision.approved does); a BEFORE INSERT trigger copies
  it, otherwise the column default generates one. Existing rows are backfilled the same way.
* `outbox_consumed (consumer, event_id)` PRIMARY KEY: a consumer records the event it handled
  in the same transaction as its effect, so a redelivered event is skipped. Tenant table
  (RLS ENABLE + FORCE); `trace_app` gets SELECT and INSERT only. Rows go away with their outbox
  row (FK ON DELETE CASCADE) when retention prunes it.
* SECURITY DEFINER functions owned by the migration role (like `trace_claim_job`), the only
  cross-tenant paths, returning no more than the relay needs:
  - `trace_claim_outbox(worker, lease_s, limit, max_attempts)`: dead-letters rows whose last
    allowed attempt lost its lease, then claims up to `limit` due rows
    (FOR UPDATE SKIP LOCKED), attempts + 1, new lease and claim token.
  - `trace_prune_outbox(older_than_s, limit)`: deletes published rows older than the
    threshold; pending and failed rows are never touched.
  - `trace_outbox_stats()`: counts and oldest age per state, without tenant identifiers.
  Delivery itself (the fenced mark and every consumer effect) runs as `trace_app` inside
  `tenant_tx` for the event's tenant.
"""

from alembic import op

revision = "0005_outbox_relay"
down_revision = "0004_decisions"
branch_labels = None
depends_on = None

UPGRADE = """
ALTER TABLE outbox
    ADD COLUMN event_id uuid,
    ADD COLUMN attempts integer NOT NULL DEFAULT 0 CHECK (attempts >= 0),
    ADD COLUMN next_attempt_at timestamptz NOT NULL DEFAULT now(),
    ADD COLUMN lease_owner text,
    ADD COLUMN lease_expires_at timestamptz,
    ADD COLUMN claim_token bigint NOT NULL DEFAULT 0,
    ADD COLUMN last_error text CHECK (last_error ~ '^[a-z][a-z0-9_.-]{0,62}:[A-Z][A-Z0-9_]{0,62}$'),
    ADD COLUMN failed_at timestamptz,
    ADD CONSTRAINT outbox_one_state CHECK (published_at IS NULL OR failed_at IS NULL);
UPDATE outbox SET event_id = COALESCE((payload->>'event_id')::uuid, gen_random_uuid());
ALTER TABLE outbox
    ALTER COLUMN event_id SET DEFAULT gen_random_uuid(),
    ALTER COLUMN event_id SET NOT NULL,
    ADD CONSTRAINT outbox_event_id_key UNIQUE (event_id);

CREATE FUNCTION trace_outbox_event_id() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    IF NEW.payload ? 'event_id' THEN
        NEW.event_id := (NEW.payload->>'event_id')::uuid;
    END IF;
    RETURN NEW;
END $$;
CREATE TRIGGER outbox_event_id BEFORE INSERT ON outbox
    FOR EACH ROW EXECUTE FUNCTION trace_outbox_event_id();

DROP INDEX outbox_unpublished;
CREATE INDEX outbox_pending ON outbox (next_attempt_at, id)
    WHERE published_at IS NULL AND failed_at IS NULL;
CREATE INDEX outbox_published ON outbox (published_at) WHERE published_at IS NOT NULL;

CREATE TABLE outbox_consumed (
    consumer text NOT NULL CHECK (consumer ~ '^[a-z][a-z0-9_.-]{0,62}$'),
    event_id uuid NOT NULL REFERENCES outbox(event_id) ON DELETE CASCADE,
    tenant_id uuid NOT NULL REFERENCES organizations(id) ON DELETE CASCADE,
    consumed_at timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (consumer, event_id)
);
CREATE INDEX outbox_consumed_event ON outbox_consumed (event_id);
ALTER TABLE outbox_consumed ENABLE ROW LEVEL SECURITY;
ALTER TABLE outbox_consumed FORCE ROW LEVEL SECURITY;
CREATE POLICY tenant_isolation ON outbox_consumed
    USING (tenant_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)
    WITH CHECK (tenant_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid);
GRANT SELECT, INSERT ON outbox_consumed TO trace_app;

CREATE FUNCTION trace_claim_outbox(p_worker text, p_lease_seconds integer, p_limit integer,
                                   p_max_attempts integer)
RETURNS TABLE (id bigint, event_id uuid, tenant_id uuid, topic text, payload jsonb,
               occurred_at timestamptz, attempts integer, claim_token bigint)
LANGUAGE plpgsql SECURITY DEFINER SET search_path = public, pg_temp AS $$
#variable_conflict use_column
BEGIN
    IF p_lease_seconds < 1 OR p_limit < 1 OR p_max_attempts < 1 THEN
        RAISE EXCEPTION 'invalid relay parameters' USING ERRCODE = '22023';
    END IF;
    -- The last allowed attempt lost its lease (relay died mid-delivery): dead letter.
    UPDATE outbox o SET failed_at = now(), last_error = 'relay:LEASE_EXPIRED',
           lease_owner = NULL, lease_expires_at = NULL
     WHERE o.id IN (SELECT x.id FROM outbox x
                     WHERE x.published_at IS NULL AND x.failed_at IS NULL
                       AND x.lease_expires_at < now() AND x.attempts >= p_max_attempts
                     FOR UPDATE SKIP LOCKED);
    RETURN QUERY
    WITH picked AS (
        SELECT x.id FROM outbox x
         WHERE x.published_at IS NULL AND x.failed_at IS NULL AND x.next_attempt_at <= now()
           AND (x.lease_expires_at IS NULL OR x.lease_expires_at < now())
           AND x.attempts < p_max_attempts
         ORDER BY x.next_attempt_at, x.id
         FOR UPDATE SKIP LOCKED
         LIMIT p_limit
    )
    UPDATE outbox o SET attempts = o.attempts + 1, claim_token = o.claim_token + 1,
           lease_owner = p_worker,
           lease_expires_at = now() + make_interval(secs => p_lease_seconds)
      FROM picked WHERE o.id = picked.id
    RETURNING o.id, o.event_id, o.tenant_id, o.topic, o.payload, o.created_at, o.attempts,
              o.claim_token;
END $$;

CREATE FUNCTION trace_prune_outbox(p_older_than_seconds integer, p_limit integer)
RETURNS integer
LANGUAGE plpgsql SECURITY DEFINER SET search_path = public, pg_temp AS $$
DECLARE
    n integer;
BEGIN
    IF p_older_than_seconds < 0 OR p_limit < 1 THEN
        RAISE EXCEPTION 'invalid retention parameters' USING ERRCODE = '22023';
    END IF;
    DELETE FROM outbox WHERE id IN (
        SELECT x.id FROM outbox x
         WHERE x.published_at IS NOT NULL
           AND x.published_at < now() - make_interval(secs => p_older_than_seconds)
         ORDER BY x.published_at
         LIMIT p_limit
         FOR UPDATE SKIP LOCKED);
    GET DIAGNOSTICS n = ROW_COUNT;
    RETURN n;
END $$;

CREATE FUNCTION trace_outbox_stats()
RETURNS TABLE (state text, events bigint, oldest_s double precision)
LANGUAGE sql SECURITY DEFINER STABLE SET search_path = public, pg_temp AS $$
    SELECT s.state, count(*), max(extract(epoch FROM now() - s.created_at))
      FROM (SELECT CASE WHEN o.published_at IS NOT NULL THEN 'published'
                        WHEN o.failed_at IS NOT NULL THEN 'failed'
                        ELSE 'pending' END AS state, o.created_at
              FROM outbox o) s
     GROUP BY s.state
$$;

REVOKE ALL ON FUNCTION trace_claim_outbox(text, integer, integer, integer),
    trace_prune_outbox(integer, integer), trace_outbox_stats() FROM PUBLIC;
GRANT EXECUTE ON FUNCTION trace_claim_outbox(text, integer, integer, integer),
    trace_prune_outbox(integer, integer), trace_outbox_stats() TO trace_app;
"""

DOWNGRADE = """
DROP FUNCTION IF EXISTS trace_outbox_stats();
DROP FUNCTION IF EXISTS trace_prune_outbox(integer, integer);
DROP FUNCTION IF EXISTS trace_claim_outbox(text, integer, integer, integer);
DROP TABLE IF EXISTS outbox_consumed;
DROP INDEX IF EXISTS outbox_published;
DROP INDEX IF EXISTS outbox_pending;
CREATE INDEX outbox_unpublished ON outbox (id) WHERE published_at IS NULL;
DROP TRIGGER IF EXISTS outbox_event_id ON outbox;
DROP FUNCTION IF EXISTS trace_outbox_event_id();
ALTER TABLE outbox
    DROP CONSTRAINT IF EXISTS outbox_event_id_key,
    DROP CONSTRAINT IF EXISTS outbox_one_state,
    DROP COLUMN IF EXISTS failed_at,
    DROP COLUMN IF EXISTS last_error,
    DROP COLUMN IF EXISTS claim_token,
    DROP COLUMN IF EXISTS lease_expires_at,
    DROP COLUMN IF EXISTS lease_owner,
    DROP COLUMN IF EXISTS next_attempt_at,
    DROP COLUMN IF EXISTS attempts,
    DROP COLUMN IF EXISTS event_id;
"""


def upgrade() -> None:
    op.execute(UPGRADE)


def downgrade() -> None:
    # Relay state (attempts, dead letters, consumer records) is lost; rows stay.
    op.execute(DOWNGRADE)
