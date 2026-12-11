"""Global daily LLM call quota in PostgreSQL (V2 AI endpoints; durable part of AI-13).

The V1 demo keeps its SQLite counter (`app.persistence.quota`). V2 runs several processes (API,
workers), so the free-tier daily cap must be shared and survive restarts: one row per UTC day.

* `llm_daily_usage` holds no tenant data (a date and a count), like `trace_job_stats()`; it has no
  grants for `trace_app` at all.
* `trace_llm_take(limit)` (SECURITY DEFINER, owner = the migration role) reserves one call
  atomically *before* the provider is contacted and answers whether it was granted; a crash or a
  timeout after the reservation counts as used, so spend is never undercounted.

Revision ID: 0009_llm_daily_quota
Revises: 0008_merge_ack_security
"""

from __future__ import annotations

from alembic import op

revision = "0009_llm_daily_quota"
down_revision = "0008_merge_ack_security"
branch_labels = None
depends_on = None

UPGRADE = """
CREATE TABLE llm_daily_usage (
    day date PRIMARY KEY,
    used integer NOT NULL DEFAULT 0 CHECK (used >= 0)
);
REVOKE ALL ON llm_daily_usage FROM PUBLIC;

CREATE FUNCTION trace_llm_take(p_limit integer)
RETURNS boolean
LANGUAGE plpgsql SECURITY DEFINER SET search_path = public, pg_temp AS $$
DECLARE
    today date := (now() AT TIME ZONE 'UTC')::date;
BEGIN
    IF p_limit IS NULL OR p_limit <= 0 THEN
        RETURN false;
    END IF;
    INSERT INTO llm_daily_usage (day, used) VALUES (today, 0) ON CONFLICT (day) DO NOTHING;
    UPDATE llm_daily_usage SET used = used + 1 WHERE day = today AND used < p_limit;
    RETURN FOUND;
END
$$;
REVOKE ALL ON FUNCTION trace_llm_take(integer) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION trace_llm_take(integer) TO trace_app;
"""

DOWNGRADE = """
DROP FUNCTION IF EXISTS trace_llm_take(integer);
DROP TABLE IF EXISTS llm_daily_usage;
"""


def upgrade() -> None:
    op.execute(UPGRADE)


def downgrade() -> None:
    op.execute(DOWNGRADE)
