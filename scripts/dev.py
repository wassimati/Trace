"""Run backend (:8000) and frontend (:5173) together; stop both cleanly (any OS).

    make dev
    cd backend && uv run python ../scripts/dev.py      # without make (Windows too)

Each server runs in its own process group so reloader children and node are stopped too.
Ctrl+C (or SIGTERM, or either server exiting) stops everything.
"""

from __future__ import annotations

import contextlib
import os
import shutil
import signal
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
API_PORT = int(os.environ.get("API_PORT", "8000"))
WEB_PORT = int(os.environ.get("WEB_PORT", "5173"))
WINDOWS = os.name == "nt"

sys.path.insert(0, str(ROOT / "scripts"))
from check_ports import in_use  # noqa: E402


def start(cmd: list[str], cwd: Path) -> subprocess.Popen[bytes]:
    exe = shutil.which(cmd[0])
    if exe is None:
        sys.exit(f"'{cmd[0]}' not found on PATH. See README prerequisites.")
    kwargs: dict = {"cwd": cwd}
    if WINDOWS:
        kwargs["creationflags"] = subprocess.CREATE_NEW_PROCESS_GROUP  # type: ignore[attr-defined]
    else:
        kwargs["start_new_session"] = True
    return subprocess.Popen([exe, *cmd[1:]], **kwargs)


def stop_all(procs: list[subprocess.Popen[bytes]]) -> None:
    """Signal every process group first, then wait; escalate to SIGKILL after 8s."""
    # Ctrl+C can arrive twice (terminal group + forwarded by `uv run`): ignore repeats.
    signal.signal(signal.SIGINT, signal.SIG_IGN)
    signal.signal(signal.SIGTERM, signal.SIG_IGN)
    alive = [p for p in procs if p.poll() is None]
    for p in alive:
        if WINDOWS:
            subprocess.run(["taskkill", "/PID", str(p.pid), "/T", "/F"], capture_output=True)
        else:
            with contextlib.suppress(ProcessLookupError):
                os.killpg(p.pid, signal.SIGTERM)
    deadline = time.monotonic() + 8
    for p in alive:
        try:
            p.wait(timeout=max(0.1, deadline - time.monotonic()))
        except subprocess.TimeoutExpired:
            if not WINDOWS:
                with contextlib.suppress(ProcessLookupError):
                    os.killpg(p.pid, signal.SIGKILL)


def main() -> int:
    busy = [p for p in (API_PORT, WEB_PORT) if in_use(p)]
    if busy:
        print(f"Port(s) {busy} already in use; stop the other process first.")
        return 1
    procs = [
        start(
            ["uv", "run", "uvicorn", "app.main:app", "--reload", "--port", str(API_PORT)],
            ROOT / "backend",
        ),
        start(["npm", "run", "dev"], ROOT / "web"),
    ]
    print(f"TRACE dev: API http://localhost:{API_PORT}  UI http://localhost:{WEB_PORT}")

    def shutdown(*_: object) -> None:
        raise KeyboardInterrupt

    signal.signal(signal.SIGTERM, shutdown)
    try:
        while all(p.poll() is None for p in procs):
            time.sleep(0.5)
        print("A dev server exited; stopping the other.")
    except KeyboardInterrupt:
        print("\nStopping TRACE dev servers...")
    finally:
        stop_all(procs)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
