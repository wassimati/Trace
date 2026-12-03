"""Planned endpoints must answer 501 NOT_IMPLEMENTED — never fake data.

When an endpoint is implemented, delete its row here and add real tests.
"""

import pytest

SESSION = {"X-Trace-Session": "s_test_session_token_0001"}
RUN = {"incident_text": "T-07 broke at 08:20"}


@pytest.mark.parametrize(
    ("method", "path", "body"),
    [
        ("POST", "/api/sessions", None),
        ("POST", "/api/sessions/s1/reset", None),
        ("GET", "/api/world", None),
        ("GET", "/api/world/graph", None),
        ("POST", "/api/runs", RUN),
        ("GET", "/api/runs/run-1", None),
        ("GET", "/api/runs/run-1/events", None),
        ("GET", "/api/runs/run-1/scenarios/sc-1", None),
        ("GET", "/api/benchmarks/latest", None),
    ],
)
def test_planned_endpoint_is_explicitly_unavailable(client, method, path, body):
    r = client.request(method, path, headers=SESSION, json=body)
    assert r.status_code == 501, r.text
    assert r.json()["error"]["code"] == "NOT_IMPLEMENTED"


def test_session_header_is_required(client):
    r = client.get("/api/world")
    assert r.status_code == 422
    assert r.json()["error"]["code"] == "VALIDATION_ERROR"


def test_create_run_requires_exactly_one_input(client):
    r = client.post("/api/runs", headers=SESSION, json={})
    assert r.status_code == 422
