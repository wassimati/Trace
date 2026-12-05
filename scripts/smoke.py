"""Smoke-check a running TRACE instance end to end (stdlib only, no API key needed).

    python3 scripts/smoke.py                         # http://localhost:8000
    python3 scripts/smoke.py http://localhost:5173   # through the Vite proxy
    python3 scripts/smoke.py http://localhost:8000 --spa  # production image: also SPA fallback

Checks: health, a sandbox session, the world, a deterministic run of the demo incident to
COMPLETED with ENGINE scenarios, a scenario detail, the latest benchmark and session isolation.
"""

from __future__ import annotations

import json
import sys
import time
import urllib.error
import urllib.request

INCIDENT = (
    "T-07 failed its pre-departure refrigeration check at 08:20. Repair needs about 90 minutes."
)


def fetch(url: str, method: str = "GET", body: dict | None = None, session: str | None = None):
    headers = {"Accept": "application/json"}
    data = None
    if body is not None:
        headers["Content-Type"] = "application/json"
        data = json.dumps(body).encode()
    if session:
        headers["X-Trace-Session"] = session
    req = urllib.request.Request(url, method=method, headers=headers, data=data)
    try:
        with urllib.request.urlopen(req, timeout=15) as r:
            raw = r.read()
            ctype = r.headers.get("Content-Type", "")
            return r.status, (json.loads(raw) if "json" in ctype else raw.decode(errors="replace"))
    except urllib.error.HTTPError as e:
        raw = e.read() or b"{}"
        try:
            return e.code, json.loads(raw)
        except ValueError:
            return e.code, {}


def wait_until_up(base: str, seconds: int = 30) -> bool:
    for _ in range(seconds):
        try:
            fetch(f"{base}/api/health")
            return True
        except (urllib.error.URLError, ConnectionError, TimeoutError):
            time.sleep(1)
    return False


class Checks:
    def __init__(self) -> None:
        self.ok = True

    def __call__(self, good: bool, label: str, detail: object = "") -> bool:
        print(f"{'PASS' if good else 'FAIL'} {label} {detail}".rstrip())
        self.ok = self.ok and bool(good)
        return bool(good)


def main() -> int:
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    base = (args[0] if args else "http://localhost:8000").rstrip("/")
    if not wait_until_up(base):
        print(f"FAIL {base} is not reachable. Is the server running? (make backend / make dev)")
        return 1
    check = Checks()

    status, body = fetch(f"{base}/api/health")
    check(status == 200 and body.get("status") == "ok", "GET /api/health", f"-> {status}")

    status, body = fetch(f"{base}/api/sessions", "POST")
    if not check(status == 201 and "session_id" in body, "POST /api/sessions", f"-> {status}"):
        return 1
    sid = body["session_id"]

    status, world = fetch(f"{base}/api/world", session=sid)
    check(status == 200 and world.get("world_id"), "GET /api/world", f"-> {status}")

    status, run = fetch(f"{base}/api/runs", "POST", {"incident_text": INCIDENT}, sid)
    if not check(status in (200, 201, 202) and "run_id" in run, "POST /api/runs", f"-> {status}"):
        return 1
    run_id = run["run_id"]
    view: dict = {}
    for _ in range(120):
        _, view = fetch(f"{base}/api/runs/{run_id}", session=sid)
        if view.get("status") in {"COMPLETED", "FAILED", "CANCELLED", "NEEDS_CLARIFICATION"}:
            break
        time.sleep(0.5)
    check(view.get("status") == "COMPLETED", "run reaches COMPLETED", view.get("status"))
    scenarios = list(view.get("candidates") or [])
    if view.get("baseline"):
        scenarios.append(view["baseline"])
    origins = {s.get("origin") for s in scenarios}
    check(bool(scenarios) and origins == {"ENGINE"}, "scenarios are ENGINE results", origins)
    if scenarios:
        sc = scenarios[0]["scenario_id"]
        status, _ = fetch(f"{base}/api/runs/{run_id}/scenarios/{sc}", session=sid)
        check(status == 200, "GET scenario detail", f"-> {status}")

    status, events = fetch(f"{base}/api/runs/{run_id}/events", session=sid)
    check(status == 200 and isinstance(events, list) and events, "GET run events", f"-> {status}")

    _, other = fetch(f"{base}/api/sessions", "POST")
    status, _ = fetch(f"{base}/api/runs/{run_id}", session=other.get("session_id"))
    check(status == 404, "another session cannot read this run", f"-> {status}")

    status, bench = fetch(f"{base}/api/benchmarks/latest")
    check(
        status == 404 or (status == 200 and bench.get("origin") == "ENGINE"),
        "GET /api/benchmarks/latest",
        f"-> {status} {bench.get('run_id', '') if isinstance(bench, dict) else ''}",
    )

    if "--spa" in sys.argv:
        status, page = fetch(f"{base}/scenarios/anything")
        check(status == 200 and "<div id=" in str(page), "SPA fallback serves index.html", status)

    print("SMOKE OK" if check.ok else "SMOKE FAILED")
    return 0 if check.ok else 1


if __name__ == "__main__":
    sys.exit(main())
