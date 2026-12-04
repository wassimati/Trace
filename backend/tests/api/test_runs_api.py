"""SYS-05: sessions, isolation, world/graph, run lifecycle, events (polling + SSE), scenarios.

Runs execute on the real DeterministicEngine with no API key (deterministic mode).
"""

from __future__ import annotations

import json
import time

import pytest

TERMINAL = {"COMPLETED", "FAILED", "CANCELLED", "NEEDS_CLARIFICATION"}
DEMO_TEXT = (
    "T-07 failed its pre-departure refrigeration check at 08:20. Repair needs about 90 minutes."
)


def session(client) -> dict[str, str]:
    r = client.post("/api/sessions")
    assert r.status_code == 201, r.text
    body = r.json()
    assert body["world_id"] == "demo-mini" and len(body["session_id"]) >= 16
    return {"X-Trace-Session": body["session_id"]}


def start(client, headers, **body) -> str:
    body.setdefault("incident_text", DEMO_TEXT)
    r = client.post("/api/runs", headers=headers, json=body)
    assert r.status_code == 202, r.text
    return r.json()["run_id"]


def wait(client, headers, run_id, timeout=20.0) -> dict:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        view = client.get(f"/api/runs/{run_id}", headers=headers).json()
        if view["status"] in TERMINAL:
            return view
        time.sleep(0.05)
    pytest.fail(f"run {run_id} did not finish")


@pytest.fixture
def done(client):
    headers = session(client)
    run_id = start(client, headers)
    return headers, run_id, wait(client, headers, run_id)


def test_unknown_session_is_404(client):
    r = client.get("/api/world", headers={"X-Trace-Session": "s_unknown_session_000000"})
    assert r.status_code == 404 and r.json()["error"]["code"] == "NOT_FOUND"


def test_world_and_graph_come_from_the_engine(client):
    headers = session(client)
    world = client.get("/api/world", headers=headers).json()
    assert world["world_id"] == "demo-mini" and world["synthetic"] is True
    graph = client.get("/api/world/graph", headers=headers).json()
    deps = [e for e in graph["edges"] if e["kind"] == "DEPENDENCY"]
    assert deps and all(e["constraints"] for e in deps)


def test_deterministic_run_completes_with_engine_results(done):
    _, _, view = done
    assert view["status"] == "COMPLETED", view.get("error")
    assert view["mode"] == "DETERMINISTIC" and view["llm_degraded"] is False
    assert view["incident"]["target_vehicle_id"] == "T-07"
    assert view["baseline"]["source"] == "NO_ACTION"
    assert view["baseline"]["metrics"]["objective_eur"] == 3300
    rows = [view["baseline"], *view["candidates"]]
    assert all(r["origin"] == "ENGINE" for r in rows)
    assert len({r["scenario_id"] for r in rows}) == len(rows)
    ranked = sorted((r for r in rows if r["rank"]), key=lambda r: r["rank"])
    assert ranked[0]["scenario_id"] == view["recommendation"]["scenario_id"]
    assert ranked[0]["metrics"]["objective_eur"] <= 65
    assert view["usage"]["simulations"] > 2 and view["usage"]["llm_calls"] == 0
    assert view["recommendation"]["evidence_ids"]


def test_events_are_ordered_deduplicated_and_resumable(client, done):
    headers, run_id, view = done
    events = client.get(f"/api/runs/{run_id}/events", headers=headers).json()
    seqs = [e["seq"] for e in events]
    assert seqs == list(range(1, len(seqs) + 1)) and seqs[-1] == view["last_event_seq"]
    assert events[0]["type"] == "RUN_STARTED" and events[-1]["type"] == "RUN_COMPLETED"
    later = client.get(f"/api/runs/{run_id}/events?after_seq=3", headers=headers).json()
    assert [e["seq"] for e in later] == seqs[3:]


def test_sse_stream_replays_after_last_event_id_and_ends(client, done):
    headers, run_id, view = done
    with client.stream(
        "GET",
        f"/api/runs/{run_id}/events",
        headers={**headers, "Accept": "text/event-stream", "Last-Event-ID": "2"},
    ) as r:
        assert r.headers["content-type"].startswith("text/event-stream")
        text = "".join(r.iter_text())
    frames = [f for f in text.split("\n\n") if f.startswith("id:")]
    ids = [int(f.split("\n")[0].removeprefix("id: ")) for f in frames]
    assert ids == list(range(3, view["last_event_seq"] + 1))
    data = json.loads(frames[-1].split("data: ", 1)[1])
    assert data["type"] == "RUN_COMPLETED"


def test_scenario_detail_has_engine_evidence_and_overlay(client, done):
    headers, run_id, view = done
    best = view["recommendation"]["scenario_id"]
    detail = client.get(f"/api/runs/{run_id}/scenarios/{best}", headers=headers).json()
    result = detail["result"]
    assert result["origin"] == "ENGINE" and result["feasible"]
    ids = {e["id"] for e in result["events"]}
    assert set(result["evidence_ids"]) <= ids
    status = {o["node_id"]: o["status"] for o in detail["node_overlay"]}
    assert status["T-07"] == "ROOT" and status["SH-21"] == "RECOVERED"
    base = client.get(
        f"/api/runs/{run_id}/scenarios/{view['baseline']['scenario_id']}", headers=headers
    ).json()
    assert {o["node_id"]: o["status"] for o in base["node_overlay"]}["SH-21"] == "MISSED"
    greedy = next(c for c in view["candidates"] if c["source"] == "GREEDY")
    g = client.get(f"/api/runs/{run_id}/scenarios/{greedy['scenario_id']}", headers=headers).json()
    assert [n["id"] for n in g["added_nodes"]] == ["DH-L-25"]


def test_sessions_are_isolated(client, done):
    _, run_id, view = done
    other = session(client)
    for path in (
        f"/api/runs/{run_id}",
        f"/api/runs/{run_id}/events",
        f"/api/runs/{run_id}/scenarios/{view['baseline']['scenario_id']}",
    ):
        r = client.get(path, headers=other)
        assert r.status_code == 404, path


def test_reset_affects_only_its_own_session(client, done):
    headers, run_id, _ = done
    other = session(client)
    other_run = start(client, other)
    wait(client, other, other_run)
    sid = headers["X-Trace-Session"]
    assert client.post(f"/api/sessions/{sid}/reset", headers=other).status_code == 404
    r = client.post(f"/api/sessions/{sid}/reset", headers=headers)
    assert r.status_code == 200 and r.json()["world_version"] == 1
    assert client.get(f"/api/runs/{run_id}", headers=headers).status_code == 404
    assert client.get(f"/api/runs/{other_run}", headers=other).status_code == 200


def test_ambiguous_text_needs_clarification_with_real_candidates(client):
    headers = session(client)
    run_id = start(
        client, headers, incident_text="The reefer at North broke at 08:20, repair 90 min"
    )
    view = wait(client, headers, run_id)
    assert view["status"] == "NEEDS_CLARIFICATION"
    assert set(view["clarification"]["candidate_ids"]) <= {"T-02", "T-03", "T-07", "T-09"}
    assert view["candidates"] == [] and view["recommendation"] is None


def test_structured_incident_and_unknown_vehicle(client):
    headers = session(client)
    incident = {"target_vehicle_id": "T-07", "at": 500, "repair_min": 90, "decision_time": 500}
    view = wait(client, headers, start(client, headers, incident_text=None, incident=incident))
    assert view["status"] == "COMPLETED"
    bad = {**incident, "target_vehicle_id": "T-99"}
    view = wait(client, headers, start(client, headers, incident_text=None, incident=bad))
    assert view["status"] == "FAILED" and view["error"]


def test_hybrid_without_a_key_is_labelled_deterministic_fallback(client):
    headers = session(client)
    view = wait(client, headers, start(client, headers, mode="HYBRID"))
    assert view["status"] == "COMPLETED" and view["llm_degraded"] is True
    events = client.get(f"/api/runs/{view['run_id']}/events", headers=headers).json()
    assert "LLM_DEGRADED" in {e["type"] for e in events}
    assert view["usage"]["llm_calls"] == 0


def test_idempotency_key_returns_the_same_run(client):
    headers = session(client)
    a = start(client, headers, idempotency_key="k-1")
    b = start(client, headers, idempotency_key="k-1")
    assert a == b
    wait(client, headers, a)
