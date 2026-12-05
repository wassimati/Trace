"""GET /api/benchmarks/latest serves only real engine reports, never fabricated ones."""

from __future__ import annotations

import json

from fastapi.testclient import TestClient

from app.config import Settings, get_settings
from app.main import create_app

META = {
    "run_id": "20261204T000000Z",
    "created_at": "2026-12-04T00:00:00+00:00",
    "duration_ms": 1,
    "mode": "DETERMINISTIC",
    "engine_version": "1.0.0",
    "app_version": "0.1.0",
    "git_commit": None,
    "world_id": "demo-mini",
    "world_version": 1,
    "case_count": 1,
    "seed": None,
    "search_budgets": {"search": {"max_simulations": 100, "beam_width": 6}},
    "python": "3.12",
}


def client_for(tmp_path) -> TestClient:
    app = create_app()
    settings = Settings(_env_file=None, trace_env="test", trace_bench_dir=str(tmp_path))
    app.dependency_overrides[get_settings] = lambda: settings
    return TestClient(app)


def test_no_benchmark_is_an_explicit_404(tmp_path):
    r = client_for(tmp_path).get("/api/benchmarks/latest")
    assert r.status_code == 404 and r.json()["error"]["code"] == "NOT_FOUND"


def test_newest_valid_engine_report_is_served(tmp_path):
    old = {"origin": "ENGINE", "meta": META, "cases": {"a": {}}, "intake": {}}
    new = {**old, "meta": {**META, "run_id": "20261205T000000Z"}, "cases": {"b": {}}}
    (tmp_path / "20261204T000000Z.json").write_text(json.dumps(old))
    (tmp_path / "20261205T000000Z.json").write_text(json.dumps(new))
    body = client_for(tmp_path).get("/api/benchmarks/latest").json()
    assert body["run_id"] == "20261205T000000Z" and "b" in body["cases"]


def test_non_engine_or_malformed_report_is_never_served(tmp_path):
    (tmp_path / "20261201T000000Z.json").write_text("{not json")
    fake = {"origin": "FIXTURE", "meta": META, "cases": {}, "intake": {}}
    (tmp_path / "20261202T000000Z.json").write_text(json.dumps(fake))
    assert client_for(tmp_path).get("/api/benchmarks/latest").status_code == 404


def test_report_without_meta_gets_its_run_id_from_the_file_name(tmp_path):
    legacy = {"origin": "ENGINE", "model": "m", "cases": {"demo": {}}, "intake": {}}
    (tmp_path / "20261204T231419Z.json").write_text(json.dumps(legacy))
    body = client_for(tmp_path).get("/api/benchmarks/latest").json()
    assert body["run_id"] == "20261204T231419Z" and body["meta"] is None


def test_committed_repository_report_is_valid():
    from app.config import REPO_ROOT

    reports = sorted((REPO_ROOT / "bench/results").glob("*.json"))
    assert reports, "bench/results has no real report"
    app = create_app()
    with TestClient(app) as c:
        body = c.get("/api/benchmarks/latest").json()
    assert body["run_id"] == reports[-1].stem and body["origin"] == "ENGINE"
