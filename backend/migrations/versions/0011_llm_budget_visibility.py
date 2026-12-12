"""Read access to the shared daily LLM budget (unified request budget, D-90).

`trace_llm_take` (0009) stays the only way to spend: one atomic conditional UPDATE per request,
day = UTC date. This adds `trace_llm_used(day)`, SECURITY DEFINER and read-only, so the API can
report actual consumption (`/metrics`: trace_llm_budget_used_today) without any grant on the
table itself. No tenant data: a date and a count.

Revision ID: 0011_llm_budget_visibility
Revises: 0010_safety_envelope_analysis
"""

from __future__ import annotations

from alembic import op

revision = "0011_llm_budget_visibility"
down_revision = "0010_safety_envelope_analysis"
branch_labels = None
depends_on = None

UPGRADE = """
CREATE FUNCTION trace_llm_used(p_day date DEFAULT NULL)
RETURNS integer
LANGUAGE sql STABLE SECURITY DEFINER SET search_path = public, pg_temp AS $$
    SELECT COALESCE(
        (SELECT used FROM llm_daily_usage
         WHERE day = COALESCE(p_day, (now() AT TIME ZONE 'UTC')::date)),
        0)
$$;
REVOKE ALL ON FUNCTION trace_llm_used(date) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION trace_llm_used(date) TO trace_app;
"""


def upgrade() -> None:
    op.execute(UPGRADE)


def downgrade() -> None:
    op.execute("DROP FUNCTION IF EXISTS trace_llm_used(date)")
