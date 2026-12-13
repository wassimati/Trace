"""Allow the `safety_envelope` analysis kind (RES-03, D-89).

A safety envelope is a report analysis like `n1_scan` and `robustness`: one tenant job, one typed
report stored as the job result. Only the CHECK on `analyses.kind` changes; the plan reference
is part of the stored request (`analyses.request`). The constraint is found by its column, so
the migration does not depend on PostgreSQL's generated constraint name.

Revision ID: 0010_safety_envelope_analysis
Revises: 0009_llm_daily_quota
"""

from __future__ import annotations

from alembic import op

revision = "0010_safety_envelope_analysis"
down_revision = "0009_llm_daily_quota"
branch_labels = None
depends_on = None

_DROP_KIND_CHECK = """
DO $$
DECLARE c text;
BEGIN
    FOR c IN
        SELECT con.conname FROM pg_constraint con
        JOIN pg_attribute att ON att.attrelid = con.conrelid AND att.attnum = ANY (con.conkey)
        WHERE con.conrelid = 'analyses'::regclass AND con.contype = 'c' AND att.attname = 'kind'
    LOOP
        EXECUTE format('ALTER TABLE analyses DROP CONSTRAINT %I', c);
    END LOOP;
END $$;
"""


def upgrade() -> None:
    op.execute(_DROP_KIND_CHECK)
    op.execute(
        "ALTER TABLE analyses ADD CONSTRAINT analyses_kind_check"
        " CHECK (kind IN ('recover', 'n1_scan', 'robustness', 'safety_envelope'))"
    )


def downgrade() -> None:
    op.execute("DELETE FROM analyses WHERE kind = 'safety_envelope'")
    op.execute(_DROP_KIND_CHECK)
    op.execute(
        "ALTER TABLE analyses ADD CONSTRAINT analyses_kind_check"
        " CHECK (kind IN ('recover', 'n1_scan', 'robustness'))"
    )
