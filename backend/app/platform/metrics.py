"""Minimal Prometheus text exposition (no extra dependency). Opt-in: TRACE_METRICS_ENABLED.

Building blocks (PLT-06): `Counter`, `Gauge` and `Histogram` families with *declared* label
names. Label cardinality is bounded in two ways:

* a label may declare a closed value set; any other value is recorded as `other`;
* every family caps its number of series (`max_series`); further label combinations are
  dropped and counted in `trace_metrics_series_dropped_total` instead of growing memory.

Label values are escaped (backslash, double quote, newline) as the text format requires.
Route labels use the matched route template (e.g. /api/runs/{run_id}), never raw paths, and no
family carries a tenant, user, job or decision identifier, or exception text.

Every process keeps its own registry: the API's `/metrics` shows the API process only, and each
worker process exposes its own counters (app.platform.metrics_server). Cross-process state
(queue depth, job counts) is read from PostgreSQL at scrape time instead (jobs_api.job_metrics).
"""

from __future__ import annotations

import hmac
import math
import threading
from collections.abc import Iterable, Mapping

from app.domain.events import RunStatus

BUCKETS = (0.005, 0.01, 0.025, 0.05, 0.1, 0.25, 0.5, 1.0, 2.5, 5.0)
"""HTTP latency buckets (seconds)."""
JOB_BUCKETS = (0.05, 0.1, 0.25, 0.5, 1.0, 2.5, 5.0, 10.0, 30.0, 60.0, 120.0, 300.0, 600.0)
"""Job execution and queue wait buckets (seconds): jobs run up to their 600 s timeout."""
OTHER = "other"
CONTENT_TYPE = "text/plain; version=0.0.4; charset=utf-8"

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
RUN_MODES = frozenset({"DETERMINISTIC", "HYBRID"})
"""app.api.schemas.RunMode values (not imported: platform does not depend on the API)."""


def escape_label(value: str) -> str:
    return value.replace("\\", "\\\\").replace("\n", "\\n").replace('"', '\\"')


def format_value(value: float) -> str:
    if isinstance(value, bool):
        return "1" if value else "0"
    if isinstance(value, int):
        return str(value)
    if math.isnan(value):
        return "NaN"
    if math.isinf(value):
        return "+Inf" if value > 0 else "-Inf"
    if value.is_integer() and abs(value) < 1e15:
        return str(int(value))
    return repr(float(value))


def _labels(pairs: Iterable[tuple[str, str]]) -> str:
    inner = ",".join(f'{k}="{escape_label(v)}"' for k, v in pairs)
    return "{" + inner + "}" if inner else ""


class _Family:
    type_ = ""

    def __init__(
        self,
        name: str,
        help_: str,
        labels: tuple[str, ...] = (),
        *,
        allowed: Mapping[str, Iterable[str]] | None = None,
        max_series: int = 200,
        registry: MetricSet | None = None,
    ) -> None:
        self.name, self.help, self.labelnames = name, help_, labels
        self.allowed = {k: frozenset(v) for k, v in (allowed or {}).items()}
        unknown = set(self.allowed) - set(labels)
        if unknown:
            raise ValueError(f"{name}: closed sets for undeclared labels {sorted(unknown)}")
        self.max_series = max_series
        self.dropped = 0
        self._lock = threading.Lock()
        self._series: dict[tuple[str, ...], list] = {}
        if registry is not None:
            registry.register(self)

    def _key(self, labels: Mapping[str, object]) -> tuple[str, ...]:
        if set(labels) != set(self.labelnames):
            raise ValueError(f"{self.name}: labels {sorted(labels)} != {list(self.labelnames)}")
        key = []
        for name in self.labelnames:
            value = str(labels[name])
            closed = self.allowed.get(name)
            if closed is not None and value not in closed:
                value = OTHER
            key.append(value)
        return tuple(key)

    def _new(self) -> list:
        return [0]

    def _slot(self, labels: Mapping[str, object]) -> list | None:
        """The series for these labels (created on first use), or None past max_series."""
        key = self._key(labels)
        slot = self._series.get(key)
        if slot is None:
            if len(self._series) >= self.max_series:
                self.dropped += 1
                return None
            slot = self._series[key] = self._new()
        return slot

    def touch(self, **labels: object) -> None:
        """Creates the series at zero, so rate()/increase() see the first event (a series
        that appears already at 1 hides that increment)."""
        with self._lock:
            self._slot(labels)

    def header(self) -> list[str]:
        return [f"# HELP {self.name} {self.help}", f"# TYPE {self.name} {self.type_}"]

    def render(self) -> list[str]:
        raise NotImplementedError


class Counter(_Family):
    type_ = "counter"

    def inc(self, amount: float = 1, **labels: object) -> None:
        if amount < 0:
            raise ValueError("a counter only goes up")
        self._add(amount, labels)

    def _add(self, amount: float, labels: Mapping[str, object]) -> None:
        with self._lock:
            slot = self._slot(labels)
            if slot is not None:
                slot[0] += amount

    def value(self, **labels: object) -> float:
        with self._lock:
            slot = self._series.get(self._key(labels))
            return slot[0] if slot else 0

    def render(self) -> list[str]:
        lines = self.header()
        with self._lock:
            for key, slot in sorted(self._series.items()):
                pairs = zip(self.labelnames, key, strict=True)
                lines.append(f"{self.name}{_labels(pairs)} {format_value(slot[0])}")
        return lines


class Gauge(Counter):
    type_ = "gauge"

    def inc(self, amount: float = 1, **labels: object) -> None:
        self._add(amount, labels)

    def dec(self, amount: float = 1, **labels: object) -> None:
        self._add(-amount, labels)

    def set(self, value: float, **labels: object) -> None:
        with self._lock:
            slot = self._slot(labels)
            if slot is not None:
                slot[0] = value


class Histogram(_Family):
    type_ = "histogram"

    def __init__(self, *args, buckets: tuple[float, ...] = BUCKETS, **kwargs) -> None:
        if not buckets or list(buckets) != sorted(set(buckets)):
            raise ValueError("buckets must be strictly increasing")
        super().__init__(*args, **kwargs)
        self.buckets = buckets

    def _new(self) -> list:
        return [0] * (len(self.buckets) + 1) + [0.0]  # count per bucket..., +Inf count, sum

    def observe(self, seconds: float, **labels: object) -> None:
        with self._lock:
            slot = self._slot(labels)
            if slot is None:
                return
            for i, bound in enumerate(self.buckets):
                if seconds <= bound:
                    slot[i] += 1
            slot[-2] += 1
            slot[-1] += seconds

    def count(self, **labels: object) -> int:
        with self._lock:
            slot = self._series.get(self._key(labels))
            return int(slot[-2]) if slot else 0

    def render(self) -> list[str]:
        lines = self.header()
        with self._lock:
            for key, slot in sorted(self._series.items()):
                pairs = list(zip(self.labelnames, key, strict=True))
                for bound, n in zip(self.buckets, slot, strict=False):
                    le = _labels([*pairs, ("le", str(float(bound)))])
                    lines.append(f"{self.name}_bucket{le} {int(n)}")
                lines.append(f"{self.name}_bucket{_labels([*pairs, ('le', '+Inf')])} {slot[-2]}")
                lines.append(f"{self.name}_sum{_labels(pairs)} {slot[-1]:.6f}")
                lines.append(f"{self.name}_count{_labels(pairs)} {slot[-2]}")
        return lines


class MetricSet:
    """An ordered collection of families rendered together (one per process)."""

    def __init__(self) -> None:
        self.families: list[_Family] = []

    def register(self, family: _Family) -> None:
        if any(f.name == family.name for f in self.families):
            raise ValueError(f"metric {family.name} is already registered")
        self.families.append(family)

    def render(self) -> str:
        lines: list[str] = []
        for family in self.families:
            lines += family.render()
        dropped = [(f.name, f.dropped) for f in self.families if f.dropped]
        if dropped:
            lines += [
                "# HELP trace_metrics_series_dropped_total Samples dropped by the series cap.",
                "# TYPE trace_metrics_series_dropped_total counter",
            ]
            lines += [f'trace_metrics_series_dropped_total{{metric="{n}"}} {d}' for n, d in dropped]
        return "\n".join(lines) + "\n" if lines else ""


def render_gauges(name: str, help_: str, samples: Iterable[tuple[Mapping[str, str], float]]) -> str:
    """One gauge family from scrape-time samples (e.g. values read from a database)."""
    lines = [f"# HELP {name} {help_}", f"# TYPE {name} gauge"]
    lines += [f"{name}{_labels(sorted(lbl.items()))} {format_value(v)}" for lbl, v in samples]
    return "\n".join(lines) + "\n"


def token_ok(authorization: str | None, token: str) -> bool:
    """Constant-time check of `Authorization: Bearer <token>` (TRACE_METRICS_TOKEN)."""
    if not authorization or not authorization.startswith("Bearer "):
        return False
    given = authorization[len("Bearer ") :].strip().encode()
    return hmac.compare_digest(given, token.encode())


class Registry(MetricSet):
    """The API process's own metrics: HTTP requests, decision approvals, demo runs."""

    def __init__(self) -> None:
        super().__init__()
        self.requests = Counter(
            "trace_http_requests_total",
            "HTTP requests by route template and status.",
            ("method", "route", "status"),
            max_series=500,
            registry=self,
        )
        self.latency = Histogram(
            "trace_http_request_duration_seconds",
            "Request latency.",
            ("method", "route"),
            max_series=300,
            registry=self,
        )
        self.decisions = Counter(
            "trace_decision_approvals_total",
            "Decision approval attempts by outcome.",
            ("outcome",),
            allowed={"outcome": DECISION_OUTCOMES},
            registry=self,
        )
        self.demo_runs = Histogram(
            "trace_demo_run_duration_seconds",
            "Demo (v1) runs executed in this API process: wall time by mode and final status.",
            ("mode", "status"),
            allowed={"mode": RUN_MODES, "status": {s.value for s in RunStatus}},
            buckets=JOB_BUCKETS,
            registry=self,
        )

    def demo_run(self, mode: str, status: str, seconds: float) -> None:
        self.demo_runs.observe(seconds, mode=mode, status=status)

    def decision(self, outcome: str) -> None:
        """Counts one approval attempt by outcome (ENG-06)."""
        self.decisions.inc(outcome=outcome if outcome in DECISION_OUTCOMES else "error")

    def observe(self, method: str, route: str, status: int, seconds: float) -> None:
        self.requests.inc(method=method, route=route, status=str(status))
        self.latency.observe(seconds, method=method, route=route)
