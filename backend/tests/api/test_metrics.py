"""PLT-06: Prometheus exposition (types, label bounds, escaping), /metrics bearer token,
per-process worker metrics and the worker's stdlib metrics server. No database needed."""

from __future__ import annotations

import re
import time
import urllib.error
import urllib.request

import pytest
from fastapi.testclient import TestClient

from app.config import Settings, get_settings
from app.jobs.metrics import WorkerMetrics
from app.main import create_app
from app.platform.metrics import (
    Counter,
    Gauge,
    Histogram,
    MetricSet,
    Registry,
    escape_label,
    format_value,
    render_gauges,
    token_ok,
)
from app.platform.metrics_server import MetricsServer

SAMPLE = re.compile(r"^([a-zA-Z_:][a-zA-Z0-9_:]*)(\{.*\})? (\S+)$")


def parse(text: str) -> tuple[dict[str, str], list[tuple[str, str, str]]]:
    """Minimal text-format check: every line is HELP/TYPE or a well-formed sample."""
    types: dict[str, str] = {}
    samples = []
    for line in text.splitlines():
        if line.startswith("# TYPE "):
            _, _, name, kind = line.split(" ", 3)
            assert kind in {"counter", "gauge", "histogram"}, line
            assert name not in types, f"duplicate TYPE for {name}"
            types[name] = kind
        elif line.startswith("# HELP "):
            continue
        else:
            m = SAMPLE.match(line)
            assert m, f"malformed sample: {line!r}"
            samples.append((m[1], m[2] or "", m[3]))
    return types, samples


def test_text_format_types_and_escaping():
    reg = MetricSet()
    c = Counter("t_total", "c", ("a",), registry=reg)
    g = Gauge("t_gauge", "g", registry=reg)
    h = Histogram("t_seconds", "h", ("a",), buckets=(0.1, 1.0), registry=reg)
    c.inc(a='quote" back\\ nl\n')
    g.set(2.5)
    g.inc(0.5)
    h.observe(0.05, a="x")
    h.observe(0.5, a="x")
    h.observe(5, a="x")
    text = reg.render()
    types, samples = parse(text)
    assert types == {"t_total": "counter", "t_gauge": "gauge", "t_seconds": "histogram"}
    assert 't_total{a="quote\\" back\\\\ nl\\n"} 1' in text
    assert "t_gauge 3" in text
    assert 't_seconds_bucket{a="x",le="0.1"} 1' in text
    assert 't_seconds_bucket{a="x",le="1.0"} 2' in text
    assert 't_seconds_bucket{a="x",le="+Inf"} 3' in text
    assert 't_seconds_count{a="x"} 3' in text
    assert 't_seconds_sum{a="x"} 5.550000' in text
    assert len(samples) == 1 + 1 + 5
    assert escape_label('a"b') == 'a\\"b'
    assert [format_value(v) for v in (3, 2.0, 0.25, float("inf"))] == ["3", "2", "0.25", "+Inf"]


def test_label_bounds_closed_sets_and_series_cap():
    reg = MetricSet()
    c = Counter("k_total", "k", ("kind",), allowed={"kind": {"a", "b"}}, registry=reg)
    c.inc(kind="a")
    c.inc(kind="tenant-1234")  # anything outside the closed set collapses to `other`
    c.inc(kind="job-5678")
    assert c.value(kind="other") == 2
    capped = Counter("cap_total", "cap", ("route",), max_series=2, registry=reg)
    for i in range(5):
        capped.inc(route=f"/r{i}")
    text = reg.render()
    assert "tenant-1234" not in text and "job-5678" not in text
    assert text.count("cap_total{") == 2
    assert 'trace_metrics_series_dropped_total{metric="cap_total"} 3' in text
    with pytest.raises(ValueError):
        c.inc(kind="a", extra="x")  # undeclared label names are a programming error
    with pytest.raises(ValueError):
        c.inc(-1, kind="a")
    with pytest.raises(ValueError):
        Counter("k_total", "dup", registry=reg)


def test_api_registry_keeps_existing_names():
    reg = Registry()
    reg.observe("GET", "/api/runs/{run_id}", 200, 0.02)
    reg.decision("approved")
    reg.decision("free text from somewhere")
    reg.demo_run("DETERMINISTIC", "COMPLETED", 1.5)
    reg.demo_run("DETERMINISTIC", "bogus", 1.5)
    text = reg.render()
    parse(text)
    assert 'trace_http_requests_total{method="GET",route="/api/runs/{run_id}",status="200"} 1' in (
        text
    )
    assert (
        'trace_http_request_duration_seconds_bucket{method="GET",route="/api/runs/{run_id}",'
        'le="0.025"} 1'
    ) in text
    assert 'trace_decision_approvals_total{outcome="error"} 1' in text
    assert 'trace_demo_run_duration_seconds_count{mode="DETERMINISTIC",status="COMPLETED"} 1' in (
        text
    )
    assert 'status="other"' in text


def test_token_compare():
    assert token_ok("Bearer s3cret", "s3cret")
    assert not token_ok("Bearer wrong", "s3cret")
    assert not token_ok("s3cret", "s3cret")
    assert not token_ok(None, "s3cret")
    assert not token_ok("Basic s3cret", "s3cret")


def _client(tmp_path, **values) -> TestClient:
    settings = Settings(
        _env_file=None, trace_env="test", trace_db_path=str(tmp_path / "t.db"), **values
    )
    app = create_app()
    app.dependency_overrides[get_settings] = lambda: settings
    return TestClient(app)


def test_metrics_token_protects_the_api_endpoint(tmp_path, caplog):
    c = _client(tmp_path, trace_metrics_enabled=True, trace_metrics_token="tok-123456")
    with caplog.at_level("DEBUG"):
        assert c.get("/metrics").status_code == 401
        assert c.get("/metrics", headers={"Authorization": "Bearer nope"}).status_code == 401
        r = c.get("/metrics", headers={"Authorization": "Bearer tok-123456"})
    assert r.status_code == 200 and "trace_http_requests_total" in r.text
    assert r.headers["content-type"].startswith("text/plain; version=0.0.4")
    assert "tok-123456" not in caplog.text and "tok-123456" not in r.text
    # without a token configured the endpoint stays open (opt-in by TRACE_METRICS_ENABLED)
    assert _client(tmp_path, trace_metrics_enabled=True).get("/metrics").status_code == 200
    # disabled metrics stay 404 even with a valid token
    off = _client(tmp_path, trace_metrics_token="tok-123456")
    assert off.get("/metrics", headers={"Authorization": "Bearer tok-123456"}).status_code == 404


def test_api_metrics_parse_and_report_demo_runs(tmp_path):
    c = _client(tmp_path, trace_metrics_enabled=True)
    sid = c.post("/api/sessions").json()["session_id"]
    headers = {"X-Trace-Session": sid}
    run = c.post(
        "/api/runs",
        headers=headers,
        json={"incident_text": "T-07 failed its refrigeration check at 08:20."},
    ).json()
    deadline = time.monotonic() + 20
    while c.get(f"/api/runs/{run['run_id']}", headers=headers).json()["status"] not in {
        "COMPLETED",
        "FAILED",
        "CANCELLED",
        "NEEDS_CLARIFICATION",
    }:
        assert time.monotonic() < deadline
        time.sleep(0.05)
    text = ""
    for _ in range(100):  # the duration is observed right after the terminal status is stored
        text = c.get("/metrics").text
        if "trace_demo_run_duration_seconds_count" in text:
            break
        time.sleep(0.05)
    types, _ = parse(text)
    assert types["trace_demo_run_duration_seconds"] == "histogram"
    assert re.search(
        r'trace_demo_run_duration_seconds_count\{mode="DETERMINISTIC",status="\w+"\} 1', text
    )
    assert "trace_demo_runs_active 0" in text
    assert "trace_llm_daily_call_limit 0" in text
    assert sid not in text and run["run_id"] not in text
    assert "trace_sse_streams 0" in text  # no platform database: no queue gauges
    assert "trace_jobs{" not in text


def test_worker_metrics_outcomes_and_labels():
    w = WorkerMetrics()
    for raw in ("succeeded", "failed:HANDLER_ERROR", "retry:TRANSIENT", "cancelled", "lease_lost"):
        w.finished.inc(queue="cpu", kind="smoke.echo", outcome=w.outcome(raw))
    w.finished.inc(queue="cpu", kind="not.a.kind", outcome=w.outcome("weird:X"))
    w.duration.observe(0.3, queue="cpu", kind="analysis.recover")
    w.pool_probe = lambda: {"size": 2, "checked_out": 1}
    text = w.render()
    types, _ = parse(text)
    assert types["trace_worker_job_duration_seconds"] == "histogram"
    assert types["trace_worker_jobs_finished_total"] == "counter"
    for outcome in ("succeeded", "failed", "retried", "cancelled", "lease_lost"):
        assert f'{{queue="cpu",kind="smoke.echo",outcome="{outcome}"}} 1' in text
    assert '{queue="cpu",kind="other",outcome="other"} 1' in text
    assert "HANDLER_ERROR" not in text and "not.a.kind" not in text
    assert 'trace_db_pool_connections{state="checked_out"} 1' in text


def _get(url: str, token: str | None = None) -> tuple[int, str]:
    req = urllib.request.Request(url)
    if token:
        req.add_header("Authorization", f"Bearer {token}")
    try:
        with urllib.request.urlopen(req, timeout=5) as r:
            return r.status, r.read().decode()
    except urllib.error.HTTPError as e:
        return e.code, ""


def test_worker_metrics_server_serves_and_protects():
    w = WorkerMetrics()
    w.claims.inc(queue="io", kind="ai.intake")
    server = MetricsServer(w.render, port=0, token="w-token-1").start()
    try:
        base = f"http://127.0.0.1:{server.port}"
        assert _get(base + "/metrics")[0] == 401
        assert _get(base + "/metrics", "bad")[0] == 401
        assert _get(base + "/other", "w-token-1")[0] == 404
        status, body = _get(base + "/metrics", "w-token-1")
        assert status == 200
        assert 'trace_worker_claims_total{queue="io",kind="ai.intake"} 1' in body
    finally:
        server.stop()
    open_server = MetricsServer(lambda: render_gauges("x", "x", [({}, 1)]), port=0).start()
    try:
        assert _get(f"http://127.0.0.1:{open_server.port}/metrics") == (
            200,
            "# HELP x x\n# TYPE x gauge\nx 1\n",
        )
    finally:
        open_server.stop()


def test_worker_series_are_primed_at_zero_for_its_queue_only():
    w = WorkerMetrics()
    w.prime("io")
    text = w.render()
    assert 'trace_worker_claims_total{queue="io",kind="ai.intake"} 0' in text
    assert (
        'trace_worker_jobs_finished_total{queue="io",kind="ai.intake",outcome="failed"} 0' in text
    )
    assert 'trace_worker_job_duration_seconds_count{queue="io",kind="ai.intake"} 0' in text
    assert "smoke.echo" not in text and 'queue="cpu"' not in text
    assert "trace_analysis_recover_seconds_count" not in text  # recover runs on cpu only
    cpu = WorkerMetrics()
    cpu.prime("cpu")
    assert 'trace_analysis_recover_seconds_count{result="error"} 0' in cpu.render()
