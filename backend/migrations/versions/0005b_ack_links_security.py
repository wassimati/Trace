"""Driver acknowledgement links: revocation, reissue, audited answers (TEN-08, D-77/D-78; Aya 1).

Written by Aya 1 in Wassim's migrations folder for her ticket (as 0005); review by Wassim.

* `revoked_at`, `revoked_by`: a planner can revoke a pending link (DELETE ...); a revoked link
  answers 410 `revoked`. An acknowledged link cannot be revoked: the receipt is kept.
* `superseded_at`: set by the server on an expired, unanswered link when a new one is issued
  for the same driver. Internal only (the link still reads EXPIRED).
* Uniqueness on live links only: the old `UNIQUE (tenant_id, decision_id, driver_id)` refused
  any new link after expiry. "Live" includes expiry time, which an index cannot test, so the
  index covers links that are unanswered, unrevoked and not superseded; issuing supersedes the
  expired ones first, in the same transaction.
* `trace_acknowledge` now also answers `revoked`, and returns the link's tenant, decision and
  driver to the server (never to the client) so the acknowledgement itself is audited in the
  same transaction. A superseded link answers `expired`.

No foreign key from `acknowledgements.decision_id` to `decisions`: decisions are append-only
with `PRIMARY KEY (tenant_id, id, sequence)`, so `(tenant_id, id)` is not unique and cannot be
referenced. Issuing checks the decision's latest row is APPROVED in the same transaction.
"""

from alembic import op

revision = "0005b_ack_links_security"
down_revision = "0005_identity_orgs_acks"
branch_labels = None
depends_on = None

UPGRADE = """
ALTER TABLE acknowledgements
    ADD COLUMN revoked_at timestamptz,
    ADD COLUMN revoked_by uuid,
    ADD COLUMN superseded_at timestamptz,
    ADD CONSTRAINT acknowledgements_revoked_by_present
        CHECK ((revoked_at IS NULL) = (revoked_by IS NULL)),
    ADD CONSTRAINT acknowledgements_answer_or_revoke
        CHECK (acknowledged_at IS NULL OR revoked_at IS NULL);
ALTER TABLE acknowledgements
    DROP CONSTRAINT acknowledgements_tenant_id_decision_id_driver_id_key;
CREATE UNIQUE INDEX acknowledgements_one_live_link
    ON acknowledgements (tenant_id, decision_id, driver_id)
    WHERE acknowledged_at IS NULL AND revoked_at IS NULL AND superseded_at IS NULL;
CREATE INDEX acknowledgements_decision ON acknowledgements (tenant_id, decision_id);
GRANT UPDATE (revoked_at, revoked_by, superseded_at) ON acknowledgements TO trace_app;

DROP FUNCTION trace_acknowledge(text);
-- outcome: 'acknowledged' (now), 'already' (answered before), 'revoked', 'expired', 'unknown'.
-- tenant/decision/driver are for the server's audit entry; the API never returns them.
CREATE FUNCTION trace_acknowledge(p_token_hash text)
RETURNS TABLE (outcome text, acknowledged_at timestamptz, link_id uuid, tenant_id uuid,
               decision_id uuid, driver_id text)
LANGUAGE plpgsql SECURITY DEFINER SET search_path = public, pg_temp AS $$
DECLARE
    r acknowledgements%ROWTYPE;
BEGIN
    SELECT * INTO r FROM acknowledgements a WHERE a.token_hash = p_token_hash FOR UPDATE;
    IF NOT FOUND THEN
        RETURN QUERY SELECT 'unknown'::text, NULL::timestamptz, NULL::uuid, NULL::uuid,
                            NULL::uuid, NULL::text;
    ELSIF r.acknowledged_at IS NOT NULL THEN
        RETURN QUERY SELECT 'already'::text, r.acknowledged_at, r.id, r.tenant_id,
                            r.decision_id, r.driver_id;
    ELSIF r.revoked_at IS NOT NULL THEN
        RETURN QUERY SELECT 'revoked'::text, NULL::timestamptz, r.id, r.tenant_id,
                            r.decision_id, r.driver_id;
    ELSIF r.expires_at <= now() OR r.superseded_at IS NOT NULL THEN
        RETURN QUERY SELECT 'expired'::text, NULL::timestamptz, r.id, r.tenant_id,
                            r.decision_id, r.driver_id;
    ELSE
        UPDATE acknowledgements SET acknowledged_at = now() WHERE id = r.id;
        RETURN QUERY SELECT 'acknowledged'::text, now(), r.id, r.tenant_id,
                            r.decision_id, r.driver_id;
    END IF;
END $$;
REVOKE ALL ON FUNCTION trace_acknowledge(text) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION trace_acknowledge(text) TO trace_app;
"""

DOWNGRADE = """
DROP FUNCTION trace_acknowledge(text);
CREATE FUNCTION trace_acknowledge(p_token_hash text)
RETURNS TABLE (outcome text, acknowledged_at timestamptz)
LANGUAGE plpgsql SECURITY DEFINER SET search_path = public, pg_temp AS $$
DECLARE
    r acknowledgements%ROWTYPE;
BEGIN
    SELECT * INTO r FROM acknowledgements a WHERE a.token_hash = p_token_hash FOR UPDATE;
    IF NOT FOUND THEN
        RETURN QUERY SELECT 'unknown'::text, NULL::timestamptz;
    ELSIF r.acknowledged_at IS NOT NULL THEN
        RETURN QUERY SELECT 'already'::text, r.acknowledged_at;
    ELSIF r.expires_at <= now() THEN
        RETURN QUERY SELECT 'expired'::text, NULL::timestamptz;
    ELSE
        UPDATE acknowledgements SET acknowledged_at = now() WHERE id = r.id;
        RETURN QUERY SELECT 'acknowledged'::text, now();
    END IF;
END $$;
REVOKE ALL ON FUNCTION trace_acknowledge(text) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION trace_acknowledge(text) TO trace_app;

REVOKE UPDATE (revoked_at, revoked_by, superseded_at) ON acknowledgements FROM trace_app;
DROP INDEX acknowledgements_decision;
DROP INDEX acknowledgements_one_live_link;
-- Fails (on purpose, nothing deleted) if a driver was reissued a link: receipts are kept.
ALTER TABLE acknowledgements
    ADD CONSTRAINT acknowledgements_tenant_id_decision_id_driver_id_key
        UNIQUE (tenant_id, decision_id, driver_id);
ALTER TABLE acknowledgements
    DROP CONSTRAINT acknowledgements_answer_or_revoke,
    DROP CONSTRAINT acknowledgements_revoked_by_present,
    DROP COLUMN superseded_at,
    DROP COLUMN revoked_by,
    DROP COLUMN revoked_at;
"""


def upgrade() -> None:
    op.execute(UPGRADE)


def downgrade() -> None:
    op.execute(DOWNGRADE)
