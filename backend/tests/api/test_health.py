from pydantic import SecretStr

from app.config import Settings, get_settings
from app.main import create_app


def test_health_reports_integration_phase_honestly(client):
    r = client.get("/api/health")
    assert r.status_code == 200
    body = r.json()
    assert body["status"] == "ok"
    assert body["version"] == "0.1.0"
    assert body["phase"] == "integration"
    assert body["llm_enabled"] is False
    # Engine (SYS-03) and orchestrator (AI-05) serve the API.
    assert body["engine_ready"] is True
    assert body["agents_ready"] is True


def test_llm_needs_flag_key_and_model():
    s = Settings(_env_file=None, trace_llm_enabled=True)
    assert s.llm_enabled is False  # no key, no model
    s = Settings(_env_file=None, trace_llm_enabled=True, gemini_api_key=SecretStr("x"))
    assert s.llm_enabled is False  # no model
    s = Settings(
        _env_file=None, trace_llm_enabled=False, gemini_api_key=SecretStr("x"), gemini_model="m"
    )
    assert s.llm_enabled is False  # flag off


def test_health_never_leaks_key():
    from fastapi.testclient import TestClient

    s = Settings(
        _env_file=None,
        trace_llm_enabled=True,
        gemini_api_key=SecretStr("super-secret-test-value"),
        gemini_model="test-model",
    )
    app = create_app()
    app.dependency_overrides[get_settings] = lambda: s
    r = TestClient(app).get("/api/health")
    assert r.json()["llm_enabled"] is True
    assert "super-secret-test-value" not in r.text


def test_unknown_api_route_uses_error_envelope(client):
    r = client.get("/api/does-not-exist")
    assert r.status_code == 404
    assert r.json()["error"]["code"] == "NOT_FOUND"
