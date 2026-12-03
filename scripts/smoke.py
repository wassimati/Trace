"""Smoke-check a running TRACE instance (stdlib only).

    python3 scripts/smoke.py                         # http://localhost:8000
    python3 scripts/smoke.py http://localhost:5173   # through the Vite proxy
    python3 scripts/smoke.py http://localhost:8000 --spa  # production image: also SPA fallback

Checks the real health endpoint and that planned endpoints answer honestly (501).
"""

from __future__ import annotations

import json
import sys
import time
import urllib.error
import urllib.request


def fetch(url: str, method: str = "GET") -> tuple[int, dict]:
    req = urllib.request.Request(url, method=method, headers={"Accept": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=10) as r:
            return r.status, json.loads(r.read())
    except urllib.error.HTTPError as e:
        return e.code, json.loads(e.read() or b"{}")


def wait_until_up(base: str, seconds: int = 20) -> bool:
    for _ in range(seconds):
        try:
            fetch(f"{base}/api/health")
            return True
        except (urllib.error.URLError, ConnectionError, TimeoutError):
            time.sleep(1)
    return False


def main() -> int:
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    base = (args[0] if args else "http://localhost:8000").rstrip("/")
    if not wait_until_up(base):
        print(f"FAIL {base} is not reachable. Is the server running? (make backend / make dev)")
        return 1
    ok = True
    status, body = fetch(f"{base}/api/health")
    good = status == 200 and body.get("status") == "ok"
    print(f"{'PASS' if good else 'FAIL'} GET /api/health -> {status} {body}")
    ok &= good
    status, body = fetch(f"{base}/api/sessions", "POST")
    code = body.get("error", {}).get("code")
    good = status == 501 and code == "NOT_IMPLEMENTED"
    print(f"{'PASS' if good else 'FAIL'} POST /api/sessions -> {status} {code} (planned)")
    ok &= good
    if "--spa" in sys.argv:
        req = urllib.request.Request(f"{base}/some/client/route")
        with urllib.request.urlopen(req, timeout=10) as r:
            html = r.read().decode()
        good = r.status == 200 and '<div id="root">' in html
        print(f"{'PASS' if good else 'FAIL'} GET /some/client/route -> SPA index.html")
        ok &= good
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
