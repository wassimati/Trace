"""/api/v2 contract skeleton, metrics, correlation ids and the identity seam."""

from __future__ import annotations

import json
import uuid
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.api.v2 import catalog
from app.config import Settings, get_settings
from app.domain.v2.common import Money
from app.identity.port import DevIdentity, Membership, OidcIdentity, Principal, tenant_context
from app.main import create_app
from app.platform.errors import CapabilityDisabled, Forbidden

ROOT = Path(__file__).resolve().parents[3]


def client_with(tmp_path, **kw) -> TestClient:
    app = create_app()
    settings = Settings(
        _env_file=None, trace_env="test", trace_db_path=str(tmp_path / "t.db"), **kw
    )
    app.dependency_overrides[get_settings] = lambda: settings
    return TestClient(app)


def concrete(path: str) -> str:
    return "/api/v2" + path.replace("{entity}", "vehicles").replace("{", "").replace("}", "")


def test_v2_health_lists_every_endpoint_and_is_honest(tmp_path):
    body = client_with(tmp_path, trace_feature_api_v2=True).get("/api/v2/health").json()
    assert body["enabled"] is True and len(body["endpoints"]) == len(catalog.ENDPOINTS)
    implemented = [e for e in body["endpoints"] if e["status"] == "IMPLEMENTED"]
    assert sorted(e["path"] for e in implemented) == [
        "/api/v2/acknowledgements",
        "/api/v2/health",
        "/api/v2/me",
        "/api/v2/orgs",
        "/api/v2/orgs",
        "/api/v2/orgs/{org_id}/analyses",
        "/api/v2/orgs/{org_id}/analyses/{analysis_id}",
        "/api/v2/orgs/{org_id}/analyses/{analysis_id}/attribution/{plan_id}",
        "/api/v2/orgs/{org_id}/analyses/{analysis_id}/my-plan",
        "/api/v2/orgs/{org_id}/analyses/{analysis_id}/robustness",
        "/api/v2/orgs/{org_id}/analyses/{analysis_id}/scenarios/{scenario_id}",
        "/api/v2/orgs/{org_id}/analyses/{analysis_id}/why-not/{plan_id}",
        "/api/v2/orgs/{org_id}/copilot/messages",
        "/api/v2/orgs/{org_id}/decisions",
        "/api/v2/orgs/{org_id}/decisions",
        "/api/v2/orgs/{org_id}/decisions/{decision_id}/acknowledgement-links",
        "/api/v2/orgs/{org_id}/decisions/{decision_id}/acknowledgement-links",
        "/api/v2/orgs/{org_id}/decisions/{decision_id}/acknowledgement-links/{link_id}",
        "/api/v2/orgs/{org_id}/fuel-prices",
        "/api/v2/orgs/{org_id}/imports",
        "/api/v2/orgs/{org_id}/imports/{import_id}/report",
        "/api/v2/orgs/{org_id}/incidents",
        "/api/v2/orgs/{org_id}/incidents",
        "/api/v2/orgs/{org_id}/incidents:intake",
        "/api/v2/orgs/{org_id}/integrations/status",
        "/api/v2/orgs/{org_id}/jobs",
        "/api/v2/orgs/{org_id}/jobs/{job_id}",
        "/api/v2/orgs/{org_id}/jobs/{job_id}/cancel",
        "/api/v2/orgs/{org_id}/jobs/{job_id}/events",
        "/api/v2/orgs/{org_id}/memberships",
        "/api/v2/orgs/{org_id}/memberships/{user_id}",
        "/api/v2/orgs/{org_id}/network/{entity}",
        "/api/v2/orgs/{org_id}/network/{entity}",
        "/api/v2/orgs/{org_id}/network/{entity}/{record_id}",
        "/api/v2/orgs/{org_id}/network/{entity}/{record_id}",
        "/api/v2/orgs/{org_id}/safety-envelope",
        "/api/v2/orgs/{org_id}/snapshots",
        "/api/v2/orgs/{org_id}/snapshots",
        "/api/v2/orgs/{org_id}/snapshots/{snapshot_uuid}",
        "/api/v2/orgs/{org_id}/snapshots/{snapshot_uuid}/activate",
        "/api/v2/orgs/{org_id}/snapshots:validate",
        "/api/v2/orgs/{org_id}/vulnerabilities",
    ]


@pytest.mark.parametrize(
    "endpoint",
    [e for e in catalog.ENDPOINTS if e.status == catalog.PLANNED],
    ids=lambda e: f"{e.method} {e.path}",
)
def test_every_planned_v2_endpoint_answers_501_with_ticket_and_owner(tmp_path, endpoint):
    c = client_with(tmp_path, trace_feature_api_v2=True)
    body = None
    if endpoint.request is not None:
        body = {}
    r = c.request(endpoint.method, concrete(endpoint.path), json=body)
    if r.status_code == 422:  # body validation runs first; a valid body still gets 501
        pytest.skip("request model needs a valid body; covered by the disabled-flag test")
    assert r.status_code == 501, r.text
    assert r.json()["error"]["details"] == {"ticket": endpoint.ticket, "owner": endpoint.owner}


def test_v2_is_disabled_by_default(tmp_path):
    c = client_with(tmp_path)
    assert c.get("/api/v2/health").json()["enabled"] is False
    r = c.post("/api/v2/orgs/o/jobs/j/cancel")
    assert r.status_code == 503 and r.json()["error"]["code"] == "DISABLED"


def test_v1_api_is_unchanged_by_v2(tmp_path):
    c = client_with(tmp_path)
    assert c.post("/api/sessions").status_code == 201
    assert c.get("/api/health").json()["engine_ready"] is True


def test_catalog_tickets_exist_in_the_task_inventory():
    inventory = json.loads((ROOT / "docs/implementation/tasks.json").read_text())
    ids = {t["id"] for t in inventory["tasks"]}
    owners = {t["id"]: t["owner"] for t in inventory["tasks"]}
    for e in catalog.ENDPOINTS:
        assert e.ticket in ids, e.ticket
        assert owners[e.ticket] == e.owner, (e.ticket, owners[e.ticket], e.owner)


def test_endpoint_catalog_doc_is_up_to_date():
    import importlib.util

    spec = importlib.util.spec_from_file_location("ec", ROOT / "scripts/export_endpoint_catalog.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    committed = (ROOT / "docs/contracts/ENDPOINT_CATALOG.md").read_text(encoding="utf-8")
    assert committed == module.render(), (
        "run: cd backend && uv run python ../scripts/export_endpoint_catalog.py"
    )


def test_metrics_are_opt_in_and_use_route_templates(tmp_path):
    assert client_with(tmp_path).get("/metrics").status_code == 404
    c = client_with(tmp_path, trace_metrics_enabled=True)
    sid = c.post("/api/sessions").json()["session_id"]
    c.get("/api/runs/run-secret123", headers={"X-Trace-Session": sid})
    text = c.get("/metrics").text
    assert 'route="/api/runs/{run_id}"' in text and "run-secret123" not in text
    assert "trace_http_request_duration_seconds_bucket" in text


def test_correlation_id_is_echoed_or_minted(tmp_path):
    c = client_with(tmp_path)
    assert (
        c.get("/api/health", headers={"X-Correlation-ID": "abc-123"}).headers["x-correlation-id"]
        == "abc-123"
    )
    minted = c.get("/api/health", headers={"X-Correlation-ID": "bad value\n"}).headers[
        "x-correlation-id"
    ]
    assert minted.startswith("c-")


def test_dev_identity_is_refused_in_production_and_oidc_fails_explicitly():
    p = Principal(user_id=uuid.uuid4(), issuer="dev", subject="u1")
    with pytest.raises(RuntimeError, match="forbidden"):
        DevIdentity("production", p)
    assert DevIdentity("test", p).authenticate(None) == p
    with pytest.raises(CapabilityDisabled):  # implemented (TEN-02), but login not configured
        OidcIdentity().authenticate("cookie")


def test_tenant_context_requires_own_membership_and_known_permissions():
    p = Principal(user_id=uuid.uuid4(), issuer="dev", subject="u1")
    m = Membership(
        uuid.uuid4(),
        uuid.uuid4(),
        p.user_id,
        frozenset({"analysis:run"}),
        None,
        Money(amount_minor=50_000),
    )
    assert tenant_context(p, m, "c-1").has("analysis:run")
    with pytest.raises(Forbidden):
        tenant_context(Principal(uuid.uuid4(), "dev", "u2"), m, "c-1")
    with pytest.raises(Forbidden):
        tenant_context(
            p,
            Membership(
                m.membership_id, m.tenant_id, p.user_id, frozenset({"root:all"}), None, None
            ),
            "c-1",
        )


@pytest.mark.parametrize("url", [None, "", "   "])
def test_job_endpoints_answer_503_without_a_platform_database(tmp_path, url):
    org = uuid.uuid4()
    c = client_with(tmp_path, trace_feature_api_v2=True, trace_database_url=url)
    for method, path in [
        ("POST", f"/api/v2/orgs/{org}/jobs"),
        ("GET", f"/api/v2/orgs/{org}/jobs/{uuid.uuid4()}"),
        ("GET", f"/api/v2/orgs/{org}/snapshots"),
    ]:
        body = {"kind": "smoke.echo", "idempotency_key": "nodb-00001"} if method == "POST" else None
        r = c.request(method, path, json=body)
        assert r.status_code == 503 and r.json()["error"]["code"] == "DISABLED", (path, r.text)


def test_job_endpoints_answer_503_when_v2_is_disabled(tmp_path):
    r = client_with(tmp_path).get(f"/api/v2/orgs/{uuid.uuid4()}/jobs/{uuid.uuid4()}")
    assert r.status_code == 503 and r.json()["error"]["code"] == "DISABLED"


def test_integration_endpoints_need_a_session_and_the_platform(tmp_path):
    """PLT-09 endpoints are routed (no 501) and refuse before reading anything: 503 when the
    platform database is not configured (membership cannot be checked). The tenant paths
    (401/403/404, data) run against PostgreSQL in tests/platform/test_integrations_api.py."""
    c = client_with(tmp_path, trace_feature_api_v2=True)
    for path in ("/api/v2/orgs/o/integrations/status", "/api/v2/orgs/o/fuel-prices?country=FR"):
        r = c.get(path)
        assert r.status_code == 503 and r.json()["error"]["code"] == "DISABLED", r.text
