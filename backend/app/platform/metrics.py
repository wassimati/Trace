"""Minimal Prometheus text exposition (no extra dependency). Opt-in: TRACE_METRICS_ENABLED.

Route labels use the matched route template (e.g. /api/runs/{run_id}), never raw paths, so
label cardinality stays bounded and no identifiers leak into metrics.
"""

from __future__ import annotations

import threading
from collections import defaultdict

BUCKETS = (0.005, 0.01, 0.025, 0.05, 0.1, 0.25, 0.5, 1.0, 2.5, 5.0)

DECISION_OUTCOMES = frozenset(
    {
        "approved",
        "replayed",
        "stale",
        "conflict",
        "forbidden",
        "unverified_constraints",
        "infeasible",
        "invalid",
        "not_found",
        "error",
    }
)
"""Closed label set of trace_decision_approvals_total (no tenant, decision or error text)."""


class Registry:
    def __init__(self) -> None:
        self._lock = threading.Lock()
        self.requests: dict[tuple[str, str, str], int] = defaultdict(int)
        self.latency: dict[tuple[str, str], list[float]] = {}
        self.latency_sum: dict[tuple[str, str], float] = defaultdict(float)
        self.decisions: dict[str, int] = defaultdict(int)

    def decision(self, outcome: str) -> None:
        """Counts one approval attempt by outcome (ENG-06)."""
        with self._lock:
            self.decisions[outcome if outcome in DECISION_OUTCOMES else "error"] += 1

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
            lines += [
                "# HELP trace_decision_approvals_total Decision approval attempts by outcome.",
                "# TYPE trace_decision_approvals_total counter",
            ]
            for outcome, n in sorted(self.decisions.items()):
                lines.append(f'trace_decision_approvals_total{{outcome="{outcome}"}} {n}')
        for name, value in sorted((gauges or {}).items()):
            lines += [f"# TYPE {name} gauge", f"{name} {value}"]
        return "\n".join(lines) + "\n"
