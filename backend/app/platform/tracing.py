"""Optional OpenTelemetry traces (PLT-06). OFF by default.

Enabled only when BOTH hold:
* TRACE_OTEL_ENABLED=true (API: Settings.trace_otel_enabled; worker: the environment);
* the optional dependency group is installed: `uv sync --group otel` (not in the default or
  platform images). If the flag is on but the SDK is missing, a warning is logged and tracing
  stays off; nothing else changes.

Export: OTLP over HTTP. Endpoint, headers, sampler and resource attributes come from the
standard OpenTelemetry variables (OTEL_EXPORTER_OTLP_ENDPOINT, OTEL_TRACES_SAMPLER, ...);
the default endpoint is http://localhost:4318.

What a span may carry (anything else is dropped by `_safe`): HTTP method, route TEMPLATE and
status code; job kind, queue, attempt, outcome and job id; the request correlation id. Never
tenant or user ids, payloads, incident text, query strings, headers or exception messages
(exceptions are recorded by type name only).

Spans produced: one SERVER span per API request (continuing an incoming W3C `traceparent`)
and one span per job attempt in a worker. The API span that enqueues a job and the worker
span that runs it are NOT linked: the job row has no column for a trace context (that needs a
migration). They are correlated by job id in the structured logs (`job.enqueued` in the API,
`job.claimed` / `job.finished` in the worker).
"""

from __future__ import annotations

import logging
import os
from collections.abc import Iterator, Mapping
from contextlib import contextmanager
from typing import Any

log = logging.getLogger("trace.tracing")

ALLOWED_ATTRIBUTES = frozenset(
    {
        "http.request.method",
        "http.route",
        "http.response.status_code",
        "trace.correlation_id",
        "trace.job.id",
        "trace.job.kind",
        "trace.job.queue",
        "trace.job.attempt",
        "trace.job.outcome",
        "error.type",
    }
)
_MAX_STR = 120

_state: dict[str, Any] = {"tracer": None, "provider": None}


def env_enabled() -> bool:
    return os.environ.get("TRACE_OTEL_ENABLED", "").strip().lower() in {"1", "true", "yes"}


def enabled() -> bool:
    return _state["tracer"] is not None


def configure(service: str, enabled_flag: bool, *, exporter: Any = None) -> bool:
    """Sets up this process's tracer. Returns True if tracing is on. `exporter` lets tests
    use an in-memory exporter (spans are then exported synchronously)."""
    if not enabled_flag:
        return False
    if _state["tracer"] is not None:
        return True
    try:
        from opentelemetry.sdk.resources import Resource
        from opentelemetry.sdk.trace import TracerProvider
        from opentelemetry.sdk.trace.export import BatchSpanProcessor, SimpleSpanProcessor
    except ImportError:
        log.warning("TRACE_OTEL_ENABLED is set but the otel group is not installed; tracing off")
        return False
    from app.config import APP_VERSION

    provider = TracerProvider(
        resource=Resource.create({"service.name": service, "service.version": APP_VERSION})
    )
    if exporter is None:
        from opentelemetry.exporter.otlp.proto.http.trace_exporter import OTLPSpanExporter

        provider.add_span_processor(BatchSpanProcessor(OTLPSpanExporter()))
    else:
        provider.add_span_processor(SimpleSpanProcessor(exporter))
    _state["provider"] = provider
    _state["tracer"] = provider.get_tracer("trace")
    log.info("tracing on for %s", service)
    return True


def shutdown() -> None:
    provider = _state["provider"]
    _state["tracer"] = _state["provider"] = None
    if provider is not None:
        provider.shutdown()


def _safe(attributes: Mapping[str, Any]) -> dict[str, Any]:
    safe: dict[str, Any] = {}
    for key, value in attributes.items():
        if key not in ALLOWED_ATTRIBUTES or value is None:
            continue
        if isinstance(value, bool | int | float):
            safe[key] = value
        else:
            safe[key] = str(value)[:_MAX_STR]
    return safe


def _attrs(keywords: Mapping[str, Any]) -> dict[str, Any]:
    """Keyword names use `__` for dots: http__route -> http.route; then the allowlist."""
    return _safe({k.replace("__", "."): v for k, v in keywords.items()})


class _Span:
    """The handle callers get; a no-op when tracing is off."""

    def __init__(self, span: Any = None) -> None:
        self._span = span

    def set(self, **attributes: Any) -> None:
        if self._span is not None:
            self._span.set_attributes(_attrs(attributes))

    def rename(self, name: str) -> None:
        if self._span is not None:
            self._span.update_name(name[:_MAX_STR])

    def error(self, exc: BaseException) -> None:
        """Marks the span failed with the exception TYPE only (messages may hold data)."""
        if self._span is not None:
            from opentelemetry.trace import Status, StatusCode

            self._span.set_attribute("error.type", type(exc).__name__)
            self._span.set_status(Status(StatusCode.ERROR))


@contextmanager
def span(
    name: str,
    *,
    server: bool = False,
    carrier: Mapping[str, str] | None = None,
    **attributes: Any,
) -> Iterator[_Span]:
    """A span named `name`; attribute keyword names use `__` for dots
    (`http__route="/api/x"` -> `http.route`). `carrier`: incoming headers (W3C traceparent)."""
    tracer = _state["tracer"]
    if tracer is None:
        yield _Span()
        return
    from opentelemetry import propagate
    from opentelemetry.trace import SpanKind

    context = None
    if carrier is not None:  # only the W3C trace context, never baggage or other headers
        context = propagate.extract(
            {k: v for k, v in carrier.items() if k.lower() in {"traceparent", "tracestate"}}
        )
    with tracer.start_as_current_span(
        name[:_MAX_STR],
        context=context,
        kind=SpanKind.SERVER if server else SpanKind.INTERNAL,
        attributes=_attrs(attributes),
        record_exception=False,  # exception messages may contain tenant data
        set_status_on_exception=False,  # the SDK would copy the message into the status
    ) as current:
        handle = _Span(current)
        try:
            yield handle
        except BaseException as exc:
            handle.error(exc)
            raise
