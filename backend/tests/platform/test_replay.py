"""ENG-02: replay of a worker-produced analysis on PostgreSQL, without any model call.

The analysis is produced by the real worker loop (`run_one`) from a snapshot compiled and
activated as in production; replay reads it back through the app role (RLS) and re-runs the
deterministic part. Any LLM adapter construction or call during replay fails the test.
"""

from __future__ import annotations

import json
import subprocess
import sys
import uuid
from pathlib import Path

import pytest
from sqlalchemy import text

from app.engine.cache_keys import EvaluationCache
from app.engine.replay import ReplayStatus
from app.engine.simulator import ENGINE_VERSION
from app.platform.replay import ReplayUnavailable, replay_analysis
from tests.platform.test_analyses import activate, create_direct, demo_doc, draft, report, work

BACKEND = Path(__file__).resolve().parents[2]


@pytest.fixture()
def demo(engines, tenants, client, member):
    """Tenant A with the demo snapshot active and the T-07 incident (as in test_analyses)."""
    a, _ = tenants
    doc = demo_doc()
    digest = activate(engines, a, doc)
    r = report(client, a, member(a), draft(doc), key="inc-t07-0001")
    assert r.status_code == 201, r.text
    return {"tenant": a, "hash": digest, "incident": r.json()}


@pytest.fixture()
def no_model(monkeypatch):
    """Every LLM adapter of app.agents raises if it is constructed or called."""
    from app.agents import budget, fake_llm, gemini_adapter

    def forbidden(*_a, **_k):
        raise AssertionError("replay must never construct or call a model")

    for cls in (fake_llm.FakeLLM, gemini_adapter.GeminiAdapter, budget.BudgetedLLM):
        monkeypatch.setattr(cls, "__init__", forbidden)
        monkeypatch.setattr(cls, "generate", forbidden)


def stored(engines, analysis_id):
    with engines[1].connect() as c:
        return c.execute(
            text("SELECT j.result FROM analyses a JOIN jobs j ON j.id = a.job_id WHERE a.id = :a"),
            {"a": analysis_id},
        ).scalar_one()


def counts(engines) -> dict[str, int]:
    with engines[1].connect() as c:
        return {
            t: c.execute(text(f"SELECT count(*) FROM {t}")).scalar_one()
            for t in ("jobs", "job_events", "outbox", "analyses", "analysis_scenarios", "audit_log")
        }


def test_replay_of_a_worker_analysis_is_identical_and_calls_no_model(demo, engines, no_model):
    rec = create_direct(engines, demo, "an-replay-0001")
    assert work(engines) == [True]
    result = stored(engines, rec.analysis_id)
    record = result["replay"]
    assert record["schema"] == "trace.replay/1" and record["snapshot_hash"] == demo["hash"]
    assert record["engine_version"] == ENGINE_VERSION and record["llm_outputs"] == []
    assert record["run"]["max_simulations"] == 100 and record["run"]["seed"] is None
    assert record["evaluations"]["count"] == result["search"]["evaluations_used"]
    assert record["recommended_plan_id"] == result["recommended_plan_id"]

    before = counts(engines)
    replay = replay_analysis(engines[0], demo["tenant"], rec.analysis_id)
    out = replay.outcome
    assert out.status == ReplayStatus.IDENTICAL, out.differences
    assert out.differences == () and out.model_calls == 0
    assert out.label == f"replay with engine v{ENGINE_VERSION}: identical to the original"
    assert out.evaluations == out.engine_runs == record["evaluations"]["count"]
    assert counts(engines) == before  # read-only: no job, event, outbox, audit or row written


def test_replay_module_does_not_import_the_ai_package():
    code = (
        "import sys, app.platform.replay, app.engine.recover_run, app.jobs.analysis_recover;"
        "print([m for m in sys.modules if m.startswith('app.agents')])"
    )
    out = subprocess.run(
        [sys.executable, "-c", code], cwd=BACKEND, capture_output=True, text=True, check=True
    )
    assert out.stdout.strip() == "[]"


def test_engine_version_change_is_labelled_resimulated(demo, engines, no_model):
    rec = create_direct(engines, demo, "an-replay-0002")
    work(engines)
    with engines[1].begin() as c:  # an analysis computed by an older engine
        c.execute(
            text(
                "UPDATE jobs SET result = jsonb_set(result, '{replay,engine_version}', '\"0.9.0\"')"
                " WHERE id = (SELECT job_id FROM analyses WHERE id = :a)"
            ),
            {"a": rec.analysis_id},
        )
    out = replay_analysis(engines[0], demo["tenant"], rec.analysis_id).outcome
    assert out.status == ReplayStatus.RESIMULATED
    assert out.label.startswith(f"re-simulated with engine v{ENGINE_VERSION}")
    assert "not the original result" in out.label and out.original_engine_version == "0.9.0"


def test_a_stored_difference_is_reported(demo, engines, no_model):
    rec = create_direct(engines, demo, "an-replay-0003")
    work(engines)
    with engines[1].begin() as c:
        c.execute(
            text(
                "UPDATE analysis_scenarios SET metrics = jsonb_set(metrics, '{late}', '99')"
                " WHERE analysis_id = :a AND position = 0"
            ),
            {"a": rec.analysis_id},
        )
    out = replay_analysis(engines[0], demo["tenant"], rec.analysis_id).outcome
    assert out.status == ReplayStatus.DIFFERENT
    assert out.differences == ("scenario 0 metrics differs",)


def test_replay_needs_a_completed_analysis_in_the_same_tenant(demo, engines, tenants):
    rec = create_direct(engines, demo, "an-replay-0004")
    with pytest.raises(ReplayUnavailable) as exc:
        replay_analysis(engines[0], demo["tenant"], rec.analysis_id)
    assert exc.value.reason == "ANALYSIS_NOT_COMPLETED"
    work(engines)
    _, other = tenants
    with pytest.raises(ReplayUnavailable) as exc:  # RLS: invisible to another tenant
        replay_analysis(engines[0], other, rec.analysis_id)
    assert exc.value.reason == "ANALYSIS_NOT_FOUND"
    with pytest.raises(ReplayUnavailable) as exc:
        replay_analysis(engines[0], demo["tenant"], uuid.uuid4())
    assert exc.value.reason == "ANALYSIS_NOT_FOUND"


def test_record_without_replay_is_refused(demo, engines):
    rec = create_direct(engines, demo, "an-replay-0005")
    work(engines)
    with engines[1].begin() as c:  # an analysis stored before ENG-02
        c.execute(
            text(
                "UPDATE jobs SET result = result - 'replay'"
                " WHERE id = (SELECT job_id FROM analyses WHERE id = :a)"
            ),
            {"a": rec.analysis_id},
        )
    with pytest.raises(ReplayUnavailable) as exc:
        replay_analysis(engines[0], demo["tenant"], rec.analysis_id)
    assert exc.value.reason == "NO_REPLAY_RECORD"


def test_worker_cache_gives_identical_analyses_and_saves_measured_evaluations(
    demo, engines, monkeypatch, no_model
):
    """Measured on the real worker path: a second analysis of the same incident in the same
    worker process runs no engine evaluation and stores identical rows."""
    import app.jobs.analysis_recover as handler

    cache = EvaluationCache(256)
    monkeypatch.setattr(handler, "evaluation_cache", lambda: cache)
    first = create_direct(engines, demo, "an-cache-0001")
    second = create_direct(engines, demo, "an-cache-0002")
    assert work(engines, 2) == [True, True]

    def rows(analysis_id):
        with engines[1].connect() as c:
            return [
                tuple(json.dumps(v, sort_keys=True) if isinstance(v, dict | list) else v for v in r)
                for r in c.execute(
                    text(
                        "SELECT scenario_id, position, plan_id, source, feasible, rank, metrics,"
                        " unchecked, detail FROM analysis_scenarios WHERE analysis_id = :a"
                        " ORDER BY position"
                    ),
                    {"a": analysis_id},
                ).all()
            ]

    assert rows(first.analysis_id) == rows(second.analysis_id)
    a, b = stored(engines, first.analysis_id), stored(engines, second.analysis_id)
    assert a["replay"] == b["replay"] and a["search"] == b["search"]
    used = a["search"]["evaluations_used"]
    assert cache.stats()["misses"] == used and cache.stats()["hits"] == used

    # replay through the same warm cache: identical, zero engine runs
    out = replay_analysis(engines[0], demo["tenant"], second.analysis_id, cache=cache).outcome
    assert out.status == ReplayStatus.IDENTICAL and out.engine_runs == 0
    print(f"\nENG-02 cache: {used} evaluations per analysis; second analysis and replay: 0 runs")


@pytest.mark.parametrize(
    ("kind", "subject", "at", "minutes"),
    [
        ("DRIVER_UNAVAILABLE", "D-05", 600, 120),
        ("LEG_DELAY", "L-12", 520, 30),
        ("SITE_DISRUPTION", "HUB-S", 600, 120),
    ],
)
def test_every_incident_kind_replays_identically(
    demo, engines, client, member, no_model, kind, subject, at, minutes
):
    """ENG-02 x ENG-04: the replay record keeps the incident's `type`, so a driver, leg or site
    analysis replays (not only a vehicle breakdown)."""
    a = demo["tenant"]
    doc = demo_doc()
    body = draft(doc, kind=kind, subject=subject, at=at, repair=minutes)
    r = report(client, a, member(a), body, key=f"inc-replay-{kind.lower()}")
    assert r.status_code == 201, r.text
    rec = create_direct(engines, {**demo, "incident": r.json()}, f"an-replay-{kind.lower()}")
    assert work(engines) == [True]
    assert stored(engines, rec.analysis_id)["replay"]["incident"]["type"] == kind
    out = replay_analysis(engines[0], a, rec.analysis_id).outcome
    assert out.status == ReplayStatus.IDENTICAL, out.differences
    assert out.model_calls == 0
