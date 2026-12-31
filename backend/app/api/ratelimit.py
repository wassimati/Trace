"""In-process sliding-window rate limiter for anonymous endpoints (ticket P0-03).

Per process by design: the demo runs one API process. The multi-tenant platform enforces
quotas in PostgreSQL (docs/adr/0005-durable-jobs.md).
"""

from __future__ import annotations

import threading
import time
from collections import deque


class SlidingWindow:
    def __init__(self, limit: int, window_s: float = 60.0, max_keys: int = 10_000) -> None:
        self.limit = limit
        self.window_s = window_s
        self.max_keys = max_keys
        self._hits: dict[str, deque[float]] = {}
        self._lock = threading.Lock()

    def allow(self, key: str, now: float | None = None) -> bool:
        t = time.monotonic() if now is None else now
        with self._lock:
            if len(self._hits) >= self.max_keys and key not in self._hits:
                self._prune(t)
                if len(self._hits) >= self.max_keys:
                    return False  # fail closed under key flooding
            hits = self._hits.setdefault(key, deque())
            while hits and hits[0] <= t - self.window_s:
                hits.popleft()
            if len(hits) >= self.limit:
                return False
            hits.append(t)
            return True

    def _prune(self, t: float) -> None:
        for k in [k for k, h in self._hits.items() if not h or h[-1] <= t - self.window_s]:
            del self._hits[k]
