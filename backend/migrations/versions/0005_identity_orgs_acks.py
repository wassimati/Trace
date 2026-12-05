"""Identity, organizations and driver acknowledgements (TEN-02, TEN-03, TEN-08; Aya 1).

Written by Aya 1 in Wassim's migrations folder for her tickets; review by Wassim.

* `trace_app` may now create organizations (POST /orgs) and provision users on first OIDC
  login (INSERT on `users`, UPDATE of `display_name` only). It still cannot update or delete
  an organization, nor change a user's issuer/subject.
* `user_sessions`: the BFF session store. The cookie holds a random token; only its SHA-256
  is stored, so a database read never yields a usable session. Global table (a session is
  not tenant data), like `users`. `trace_app` may only set `revoked_at` on update.
* `trace_user_memberships(user)`: a user's memberships across organizations, for GET /me and
  GET /orgs. Memberships are tenant tables under forced RLS, so listing them across tenants
  needs this SECURITY DEFINER function (owner `trace_migrator`, BYPASSRLS). It returns only
  the caller-supplied user's rows; the API passes the authenticated user, never a client id.
* `acknowledgements`: driver acknowledgement links of an approved decision. Tenant table,
  RLS ENABLE + FORCE. The link token is never stored, only its SHA-256. `trace_acknowledge`
  (SECURITY DEFINER) answers the public, unauthenticated POST /acknowledgements/{token}:
  one decision per token, refused once expired or already answered.
"""

from alembic import op

revision = "0005_identity_orgs_acks"
down_revision = "0004_decisions"
branch_labels = None
depends_on = None

UPGRADE = """
GRANT INSERT ON organizations TO trace_app;
GRANT INSERT ON users TO trace_app;
GRANT UPDATE (display_name) ON users TO trace_app;

CREATE TABLE user_sessions (
    token_hash text PRIMARY KEY CHECK (token_hash ~ '^[0-9a-f]{64}$'),
    user_id uuid NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    created_at timestamptz NOT NULL DEFAULT now(),
    expires_at timestamptz NOT NULL,
    revoked_at timestamptz,
    CHECK (expires_at > created_at)
);
CREATE INDEX user_sessions_user ON user_sessions (user_id);
GRANT SELECT, INSERT ON user_sessions TO trace_app;
GRANT UPDATE (revoked_at) ON user_sessions TO trace_app;

CREATE FUNCTION trace_user_memberships(p_user uuid)
RETURNS TABLE (membership_id uuid, tenant_id uuid, permissions text[], site_ids text[],
               approval_limit_minor bigint, currency char(3), org_name text,
               org_created_at timestamptz)
LANGUAGE sql STABLE SECURITY DEFINER SET search_path = public, pg_temp AS $$
    SELECT m.id, m.tenant_id, m.permissions, m.site_ids, m.approval_limit_minor, m.currency,
           o.name, o.created_at
      FROM memberships m JOIN organizations o ON o.id = m.tenant_id
     WHERE m.user_id = p_user
     ORDER BY o.created_at DESC, o.id DESC
$$;
REVOKE ALL ON FUNCTION trace_user_memberships(uuid) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION trace_user_memberships(uuid) TO trace_app;

CREATE TABLE acknowledgements (
    id uuid PRIMARY KEY,
    tenant_id uuid NOT NULL REFERENCES organizations(id) ON DELETE CASCADE,
    decision_id uuid NOT NULL,
    driver_id text NOT NULL CHECK (length(driver_id) BETWEEN 1 AND 64),
    token_hash text NOT NULL UNIQUE CHECK (token_hash ~ '^[0-9a-f]{64}$'),
    created_by uuid NOT NULL,
    created_at timestamptz NOT NULL DEFAULT now(),
    expires_at timestamptz NOT NULL,
    acknowledged_at timestamptz,
    CHECK (expires_at > created_at),
    UNIQUE (tenant_id, decision_id, driver_id)
);
ALTER TABLE acknowledgements ENABLE ROW LEVEL SECURITY;
ALTER TABLE acknowledgements FORCE ROW LEVEL SECURITY;
CREATE POLICY tenant_isolation ON acknowledgements
    USING (tenant_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)
    WITH CHECK (tenant_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid);
GRANT SELECT, INSERT ON acknowledgements TO trace_app;

-- Public acknowledgement: returns one row describing the outcome, never another tenant's data.
-- outcome: 'acknowledged' (now), 'already' (answered before), 'expired', 'unknown'.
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
"""

DOWNGRADE = """
DROP FUNCTION IF EXISTS trace_acknowledge(text);
DROP TABLE IF EXISTS acknowledgements;
DROP FUNCTION IF EXISTS trace_user_memberships(uuid);
DROP TABLE IF EXISTS user_sessions;
REVOKE UPDATE (display_name) ON users FROM trace_app;
REVOKE INSERT ON users FROM trace_app;
REVOKE INSERT ON organizations FROM trace_app;
"""


def upgrade() -> None:
    op.execute(UPGRADE)


def downgrade() -> None:
    op.execute(DOWNGRADE)
