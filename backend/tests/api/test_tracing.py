"""PLT-06: optional OpenTelemetry traces. Off by default; when on, spans carry only
allowlisted attributes (route templates, job kind/queue, no tenant data or messages)."""

from __future__ import annotations

import sys

import pytest
from fastapi.testclient import TestClient

from app.config import Settings, get_settings
from app.main import create_app
from app.platform import tracing


@pytest.fixture(autouse=True)
def _reset():
    tracing.shutdown()
    yield
    tracing.shutdown()


def test_tracing_is_off_by_default(tmp_path):
    assert Settings(_env_file=None).trace_otel_enabled is False
    app = create_app()
    settings = Settings(_env_file=None, trace_env="test", trace_db_path=str(tmp_path / "t.db"))
    app.dependency_overrides[get_settings] = lambda: settings
    assert TestClient(app).get("/api/health").status_code == 200
    assert not tracing.enabled()
    with tracing.span("noop", tenant_id="x") as s:
        s.set(trace__job__kind="smoke.echo")  # no-op, no error


def test_flag_without_the_sdk_keeps_tracing_off(monkeypatch, caplog):
    monkeypatch.setitem(sys.modules, "opentelemetry.sdk.trace", None)  # simulate: not installed
    assert tracing.configure("trace-test", True) is False
    assert not tracing.enabled()
    assert "otel group is not installed" in caplog.text


def _memory():
    pytest.importorskip("opentelemetry.sdk", reason="needs: uv sync --group otel")
    from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter

    exporter = InMemorySpanExporter()
    assert tracing.configure("trace-test", True, exporter=exporter)
    return exporter


def test_api_spans_use_route_templates_and_continue_traceparent(tmp_path):
    exporter = _memory()
    app = create_app()
    settings = Settings(_env_file=None, trace_env="test", trace_db_path=str(tmp_path / "t.db"))
    app.dependency_overrides[get_settings] = lambda: settings
    client = TestClient(app)
    parent = "00-0af7651916cd43dd8448eb211c80319c-b7ad6b7169203331-01"
    r = client.get(
        "/api/runs/run-secret-123?token=hunter2",
        headers={"traceparent": parent, "X-Trace-Session": "s_secret_session_0000000"},
    )
    assert r.status_code == 404
    (span,) = exporter.get_finished_spans()
    assert span.name == "GET /api/runs/{run_id}"
    assert format(span.context.trace_id, "032x") == "0af7651916cd43dd8448eb211c80319c"
    attrs = dict(span.attributes)
    assert attrs["http.route"] == "/api/runs/{run_id}"
    assert attrs["http.response.status_code"] == 404
    assert set(attrs) <= tracing.ALLOWED_ATTRIBUTES
    dump = repr(attrs) + span.name
    for secret in ("run-secret-123", "hunter2", "s_secret_session"):
        assert secret not in dump


def test_job_spans_drop_unlisted_attributes_and_exception_messages():
    exporter = _memory()
    with (
        pytest.raises(RuntimeError),
        tracing.span(
            "job smoke.echo",
            trace__job__kind="smoke.echo",
            trace__job__queue="cpu",
            tenant_id="tenant-uuid",
            payload={"incident": "free text"},
        ),
    ):
        raise RuntimeError("incident text of tenant A")
    (span,) = exporter.get_finished_spans()
    attrs = dict(span.attributes)
    assert attrs == {
        "trace.job.kind": "smoke.echo",
        "trace.job.queue": "cpu",
        "error.type": "RuntimeError",
    }
    assert not span.events  # no recorded exception event
    assert span.status.status_code.name == "ERROR"
    assert "incident text" not in (span.status.description or "")
