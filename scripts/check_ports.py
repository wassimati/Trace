"""Fail fast with a clear message if a development port is already taken (stdlib only).

cd backend && uv run python ../scripts/check_ports.py 8000 5173
"""

from __future__ import annotations

import socket
import sys


def in_use(port: int) -> bool:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.settimeout(0.3)
        return s.connect_ex(("127.0.0.1", port)) == 0


def main() -> int:
    busy = [p for p in map(int, sys.argv[1:]) if in_use(p)]
    for p in busy:
        hint = f"macOS/Linux: lsof -nP -iTCP:{p} -sTCP:LISTEN; Windows: netstat -ano | findstr :{p}"
        print(f"Port {p} is already in use. Stop the other process ({hint}).")
    return 1 if busy else 0


if __name__ == "__main__":
    raise SystemExit(main())
