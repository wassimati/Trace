"""The unified AI request budget (D-90) on PostgreSQL: one atomic, UTC-daily counter shared by
the V2 API, the workers, V1 runs and benchmarks. Skipped unless TRACE_TEST_PG_ADMIN_URL is set.
"""

from __future__ import annotations

import os
import threading

import pytest

if not os.environ.get("TRACE_TEST_PG_ADMIN_URL"):
    pytest.skip("needs TRACE_TEST_PG_ADMIN_URL (PostgreSQL)", allow_module_level=True)
pytest.importorskip("sqlalchemy", reason="needs: uv sync --group platform")

from sqlalchemy import text
from sqlalchemy.exc import ProgrammingError

from app.agents.llm_port import ProviderUnavailable
from app.config import Settings
from app.platform.db import make_engine
from app.platform.llm_budget import used_today
from app.platform.llm_quota import PgDailyLimit
from tests.platform.test_ai_recover import PROPOSAL, ai, run  # noqa: F401  (fixture)
from tests.platform.test_analyses import demo, url  # noqa: F401  (fixture)


def _reset(engines) -> None:
    with engines[1].begin() as c:  # migration role: the app role has no grant on the table
        c.execute(text("DELETE FROM llm_daily_usage"))


def test_concurrent_reservations_from_two_processes_never_exceed_the_limit(engines, pg_urls):
    """24 requests race from two independent connection pools (an API and a worker process):
    exactly `limit` are granted, the rest refused before any provider contact."""
    _reset(engines)
    api = make_engine(pg_urls["app"], pool_size=12)
    worker = make_engine(pg_urls["app"], pool_size=12)
    limit, granted, refused = 7, [], []
    start = threading.Barrier(24)

    def one(engine) -> None:
        start.wait()
        try:
            PgDailyLimit(limit, engine).take()
            granted.append(1)
        except ProviderUnavailable:
            refused.append(1)

    threads = [threading.Thread(target=one, args=(api if n % 2 else worker,)) for n in range(24)]
    for t in threads:
        t.start()
    for t in threads:
        t.join(30)
    assert (len(granted), len(refused)) == (limit, 24 - limit)
    assert used_today(api) == limit == used_today(worker)


def test_the_day_is_utc_and_a_new_day_starts_at_zero(engines):
    _reset(engines)
    with engines[1].begin() as c:
        c.execute(
            text(
                "INSERT INTO llm_daily_usage (day, used)"
                " VALUES ((now() AT TIME ZONE 'UTC')::date - 1, 20)"
            )
        )
    PgDailyLimit(20, engines[0]).take()  # yesterday's full budget does not block today
    with engines[1].begin() as c:
        rows = dict(c.execute(text("SELECT day, used FROM llm_daily_usage")).all())
        today = c.execute(text("SELECT (now() AT TIME ZONE 'UTC')::date")).scalar_one()
    assert rows[today] == 1 and len(rows) == 2
    assert used_today(engines[0]) == 1


def test_the_app_role_reads_consumption_only_through_the_function(engines):
    _reset(engines)
    with pytest.raises(ProgrammingError), engines[0].begin() as c:
        c.execute(text("SELECT * FROM llm_daily_usage"))
    with pytest.raises(ProgrammingError), engines[0].begin() as c:
        c.execute(text("UPDATE llm_daily_usage SET used = 0"))
    assert used_today(engines[0]) == 0
    with pytest.raises(ProviderUnavailable):
        PgDailyLimit(0, engines[0]).take()  # limit 0 = no calls, nothing counted
    assert used_today(engines[0]) == 0


def test_metrics_show_the_shared_consumption(make_client, engines):
    _reset(engines)
    for _ in range(3):
        PgDailyLimit(20, engines[0]).take()
    body = make_client(trace_daily_llm_call_limit=20).get("/metrics").text
    assert "trace_llm_budget_used_today 3" in body
    assert "trace_llm_budget_limit 20" in body
    assert 'trace_llm_requests_total{purpose="strategist",outcome="budget_refused"}' in body
    assert "test-only-not-a-key" not in body


def test_v1_runs_use_the_shared_counter_when_the_platform_database_is_set(pg_urls, tmp_path):
    from app.api.service import TraceService
    from app.persistence.quota import PersistentDailyLimit

    shared = TraceService(
        Settings(
            _env_file=None,
            trace_db_path=str(tmp_path / "v1.db"),
            trace_database_url=pg_urls["app"],
            trace_daily_llm_call_limit=20,
        )
    )
    alone = TraceService(Settings(_env_file=None, trace_db_path=str(tmp_path / "v1b.db")))
    assert isinstance(shared.daily, PgDailyLimit)
    _reset_used = shared.daily.used_today  # the demo /metrics gauge reads this (all processes)
    shared.daily.take()
    assert shared.daily.used_today == _reset_used + 1
    assert isinstance(alone.daily, PersistentDailyLimit)  # the stand-alone V1 demo only


def test_what_the_api_spends_the_worker_can_no_longer_spend(ai, demo, engines):  # noqa: F811
    """API intake and an AI analysis job share one budget: with the day's limit used up by the
    API, the analysis falls back without contacting the provider and says so."""
    _reset(engines)
    c, fake = ai('{"kind": "VEHICLE_BREAKDOWN"}', PROPOSAL, daily=1)
    r = c.post(
        url(demo["tenant"], "incidents:intake"),
        json={"text": "T-07 ist liegengeblieben", "snapshot_id": demo["doc"]["snapshot_id"]},
        headers=demo["cookies"],
    )
    assert r.status_code in (200, 422) and len(fake.prompts) == 1
    assert used_today(engines[0]) == 1
    view = run(c, demo, "an-ai-shared-01", engines)
    assert view["job"]["result"]["ai"]["source"] == "rules_after_model_failure"
    assert len(fake.prompts) == 1 and used_today(engines[0]) == 1
