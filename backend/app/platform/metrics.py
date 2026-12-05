"""Minimal Prometheus text exposition (no extra dependency). Opt-in: TRACE_METRICS_ENABLED.

Route labels use the matched route template (e.g. /api/runs/{run_id}), never raw paths, so
label cardinality stays bounded and no identifiers leak into metrics.
"""

from __future__ import annotations

import threading
from collections import defaultdict

BUCKETS = (0.005, 0.01, 0.025, 0.05, 0.1, 0.25, 0.5, 1.0, 2.5, 5.0)


class Registry:
    def __init__(self) -> None:
        self._lock = threading.Lock()
        self.requests: dict[tuple[str, str, str], int] = defaultdict(int)
        self.latency: dict[tuple[str, str], list[float]] = {}
        self.latency_sum: dict[tuple[str, str], float] = defaultdict(float)

    def observe(self, method: str, route: str, status: int, seconds: float) -> None:
        with self._lock:
            self.requests[(method, route, str(status))] += 1
            key = (method, route)
            counts = self.latency.setdefault(key, [0.0] * (len(BUCKETS) + 1))
            for i, bound in enumerate(BUCKETS):
                if seconds <= bound:
                    counts[i] += 1
            counts[-1] += 1
            self.latency_sum[key] += seconds

    def render(self, gauges: dict[str, float] | None = None) -> str:
        lines = [
            "# HELP trace_http_requests_total HTTP requests by route template and status.",
            "# TYPE trace_http_requests_total counter",
        ]
        with self._lock:
            for (m, r, s), n in sorted(self.requests.items()):
                lines.append(
                    f'trace_http_requests_total{{method="{m}",route="{r}",status="{s}"}} {n}'
                )
            lines += [
                "# HELP trace_http_request_duration_seconds Request latency.",
                "# TYPE trace_http_request_duration_seconds histogram",
            ]
            for (m, r), counts in sorted(self.latency.items()):
                labels = f'method="{m}",route="{r}"'
                for bound, n in zip(BUCKETS, counts, strict=False):
                    lines.append(
                        f'trace_http_request_duration_seconds_bucket{{{labels},le="{bound}"}} {int(n)}'  # noqa: E501
                    )
                lines.append(
                    f'trace_http_request_duration_seconds_bucket{{{labels},le="+Inf"}} {int(counts[-1])}'  # noqa: E501
                )
                lines.append(
                    f"trace_http_request_duration_seconds_sum{{{labels}}} {self.latency_sum[(m, r)]:.6f}"  # noqa: E501
                )
                lines.append(
                    f"trace_http_request_duration_seconds_count{{{labels}}} {int(counts[-1])}"
                )
        for name, value in sorted((gauges or {}).items()):
            lines += [f"# TYPE {name} gauge", f"{name} {value}"]
        return "\n".join(lines) + "\n"
