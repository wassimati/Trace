"""Incidents, analyses and their evaluated scenarios (ENG-05; incidents split from ENG-04).

* `incidents`: one reported incident, an `IncidentDraft` pinned to the snapshot it was observed
  on. Idempotent per tenant (`Idempotency-Key` header).
* `analyses`: one analysis request. It is created in the same transaction as its job
  (`job_id`, unique), and is idempotent per tenant (`idempotency_key`, the same key as its
  job). Result columns stay NULL until the worker finishes.
* `analysis_scenarios`: the evaluated plans of one analysis (`ScenarioMetricsV2` in integer
  minor units, the v1-shaped `ScenarioDetail`), written in the worker's fenced success
  transaction, so they appear exactly when the job turns `succeeded`, never partially, and a
  worker that lost its lease writes nothing.

All three: RLS ENABLE + FORCE with the tenant policy, granted to the app role only.
"""

from alembic import op

revision = "0003_incidents_analyses"
down_revision = "0002_jobs_api_network"
branch_labels = None
depends_on = None

POLICY = """
ALTER TABLE {t} ENABLE ROW LEVEL SECURITY;
ALTER TABLE {t} FORCE ROW LEVEL SECURITY;
CREATE POLICY tenant_isolation ON {t}
    USING (tenant_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)
    WITH CHECK (tenant_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid);
"""

UPGRADE = (
    """
CREATE TABLE incidents (
    tenant_id uuid NOT NULL REFERENCES organizations(id) ON DELETE CASCADE,
    id uuid NOT NULL,
    kind text NOT NULL,
    snapshot_id text NOT NULL,
    draft jsonb NOT NULL,
    idempotency_key text,
    created_by uuid,
    created_at timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (tenant_id, id),
    UNIQUE (tenant_id, idempotency_key)
);
CREATE INDEX incidents_newest ON incidents (tenant_id, created_at DESC, id DESC);

CREATE TABLE analyses (
    tenant_id uuid NOT NULL REFERENCES organizations(id) ON DELETE CASCADE,
    id uuid NOT NULL,
    kind text NOT NULL CHECK (kind IN ('recover', 'n1_scan', 'robustness')),
    incident_id uuid,
    snapshot_hash text NOT NULL CHECK (snapshot_hash ~ '^sha256:[0-9a-f]{64}$'),
    job_id uuid NOT NULL UNIQUE REFERENCES jobs(id) ON DELETE CASCADE,
    idempotency_key text NOT NULL,
    request jsonb NOT NULL,
    created_by uuid,
    created_at timestamptz NOT NULL DEFAULT now(),
    -- written with the job result, in the worker's fenced transaction
    engine_version text,
    result_schema text,
    recommended_plan_id text,
    completed_at timestamptz,
    PRIMARY KEY (tenant_id, id),
    UNIQUE (tenant_id, idempotency_key),
    FOREIGN KEY (tenant_id, incident_id) REFERENCES incidents (tenant_id, id)
);

CREATE TABLE analysis_scenarios (
    tenant_id uuid NOT NULL,
    analysis_id uuid NOT NULL,
    scenario_id text NOT NULL,
    position integer NOT NULL CHECK (position >= 0),
    plan_id text NOT NULL,
    source text NOT NULL,
    feasible boolean NOT NULL,
    rank integer CHECK (rank >= 1),
    metrics jsonb NOT NULL,
    unchecked jsonb NOT NULL DEFAULT '[]',
    detail jsonb NOT NULL,
    PRIMARY KEY (tenant_id, analysis_id, scenario_id),
    UNIQUE (tenant_id, analysis_id, position),
    FOREIGN KEY (tenant_id, analysis_id) REFERENCES analyses (tenant_id, id) ON DELETE CASCADE
);
"""
    + "".join(POLICY.format(t=t) for t in ("incidents", "analyses", "analysis_scenarios"))
    + """
GRANT SELECT, INSERT ON incidents TO trace_app;
GRANT SELECT, INSERT, UPDATE ON analyses TO trace_app;
GRANT SELECT, INSERT ON analysis_scenarios TO trace_app;
"""
)

DOWNGRADE = """
DROP TABLE analysis_scenarios;
DROP TABLE analyses;
DROP TABLE incidents;
"""


def upgrade() -> None:
    op.execute(UPGRADE)


def downgrade() -> None:
    op.execute(DOWNGRADE)
