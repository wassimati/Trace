"""Decision records (ENG-06): append-only, hash-chained per tenant.

* One row per decision transition. ENG-06 writes only `APPROVED` rows; `INVALIDATED` and
  `EXECUTED` (contract states) are appended by later tickets as new rows, never by updating.
* `trace_app` gets SELECT and INSERT only: a stored decision cannot be changed or deleted by
  the application role (same rule as `audit_log`).
* `UNIQUE (tenant_id, sequence)`: the per-tenant chain position (`record_hash` =
  sha256(previous_record_hash || canonical record)).
* `UNIQUE (tenant_id, idempotency_key)`: approval requests are idempotent per tenant.
* Partial unique index: at most one `APPROVED` decision per (tenant, snapshot). The engine
  evaluates every plan against the snapshot alone, so a second plan approved on the same
  snapshot was never checked against the first one (D-39). This is the database backstop of
  the check done under the operational-state lock.
* `claims`: the resources (vehicle:, driver:, leg:, shipment:) the approved plan reaches. A
  new approval overlapping an `APPROVED` decision that no `INVALIDATED` row releases is
  refused on any snapshot (D-39); GIN index for the `&&` overlap test.
* `plan` and `evidence` copy what was approved (actions, fresh metrics, verified and
  unverified constraints, sites), so a later change elsewhere cannot rewrite it.
"""

from alembic import op

revision = "0004_decisions"
down_revision = "0003_incidents_analyses"
branch_labels = None
depends_on = None

UPGRADE = """
CREATE TABLE decisions (
    tenant_id uuid NOT NULL REFERENCES organizations(id) ON DELETE CASCADE,
    id uuid NOT NULL,
    sequence integer NOT NULL CHECK (sequence >= 1),
    status text NOT NULL CHECK (status IN ('APPROVED', 'INVALIDATED', 'EXECUTED')),
    analysis_id uuid NOT NULL,
    scenario_id text NOT NULL,
    plan_id text NOT NULL,
    incident_id uuid NOT NULL,
    snapshot_hash text NOT NULL CHECK (snapshot_hash ~ '^sha256:[0-9a-f]{64}$'),
    engine_version text NOT NULL,
    result_schema text NOT NULL,
    objective_minor bigint NOT NULL,
    currency char(3) NOT NULL,
    approved_by uuid NOT NULL,
    approved_at timestamptz NOT NULL,
    comment text NOT NULL DEFAULT '',
    idempotency_key text NOT NULL,
    request jsonb NOT NULL,
    plan jsonb NOT NULL,
    evidence jsonb NOT NULL,
    claims text[] NOT NULL,
    correlation_id text NOT NULL,
    previous_record_hash text,
    record_hash text NOT NULL,
    PRIMARY KEY (tenant_id, id, sequence),
    UNIQUE (tenant_id, sequence),
    UNIQUE (tenant_id, idempotency_key),
    FOREIGN KEY (tenant_id, analysis_id) REFERENCES analyses (tenant_id, id),
    FOREIGN KEY (tenant_id, analysis_id, scenario_id)
        REFERENCES analysis_scenarios (tenant_id, analysis_id, scenario_id),
    FOREIGN KEY (tenant_id, incident_id) REFERENCES incidents (tenant_id, id)
);
CREATE UNIQUE INDEX decisions_one_approved_per_snapshot
    ON decisions (tenant_id, snapshot_hash) WHERE status = 'APPROVED';
CREATE INDEX decisions_claims ON decisions USING gin (claims);
ALTER TABLE decisions ENABLE ROW LEVEL SECURITY;
ALTER TABLE decisions FORCE ROW LEVEL SECURITY;
CREATE POLICY tenant_isolation ON decisions
    USING (tenant_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)
    WITH CHECK (tenant_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid);
GRANT SELECT, INSERT ON decisions TO trace_app;
"""

DOWNGRADE = "DROP TABLE decisions;"


def upgrade() -> None:
    op.execute(UPGRADE)


def downgrade() -> None:
    op.execute(DOWNGRADE)
