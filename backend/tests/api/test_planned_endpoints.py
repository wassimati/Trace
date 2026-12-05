"""Planned or deferred endpoints never fake data; request validation uses the error envelope."""

SESSION = {"X-Trace-Session": "s_test_session_token_0001"}
RUN = {"incident_text": "T-07 broke at 08:20"}


def test_p1_approve_endpoint_is_not_registered(client):
    # P1 (deferred): must not pretend to exist.
    r = client.post("/api/runs/run-1/approve", headers=SESSION, json={})
    assert r.status_code in (404, 405)


def test_session_header_is_required(client):
    r = client.get("/api/world")
    assert r.status_code == 422
    assert r.json()["error"]["code"] == "VALIDATION_ERROR"


def test_create_run_requires_exactly_one_input(client):
    r = client.post("/api/runs", headers=SESSION, json={})
    assert r.status_code == 422
