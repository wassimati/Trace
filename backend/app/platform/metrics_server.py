"""A tiny stdlib HTTP server that exposes one process's metrics (PLT-06).

Used by worker processes, which have no web framework: `GET /metrics` returns the text
produced by `render()`; every other path answers 404. It runs in a daemon thread and never
touches the job loop. Off unless a port is configured (TRACE_WORKER_METRICS_PORT).

When `token` is set (TRACE_METRICS_TOKEN), requests must carry `Authorization: Bearer <token>`
(compared in constant time); the token is never logged. Request logging is disabled, so
neither paths nor headers reach the worker's logs.
"""

from __future__ import annotations

import logging
import threading
from collections.abc import Callable
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from app.platform.metrics import CONTENT_TYPE, token_ok

log = logging.getLogger("trace.metrics")


class MetricsServer:
    def __init__(
        self,
        render: Callable[[], str],
        *,
        host: str = "127.0.0.1",
        port: int = 0,
        token: str | None = None,
    ) -> None:
        self.render, self.token = render, token or None
        outer = self

        class Handler(BaseHTTPRequestHandler):
            server_version = "trace-metrics"
            sys_version = ""

            def do_GET(self) -> None:
                if self.path.split("?", 1)[0] != "/metrics":
                    self._send(404, "not found\n")
                    return
                if outer.token and not token_ok(self.headers.get("Authorization"), outer.token):
                    self._send(401, "unauthorized\n", {"WWW-Authenticate": "Bearer"})
                    return
                try:
                    body = outer.render()
                except Exception:  # a broken collector must not kill the server thread
                    log.warning("metrics render failed")
                    self._send(500, "metrics unavailable\n")
                    return
                self._send(200, body)

            def _send(self, status: int, body: str, headers: dict | None = None) -> None:
                data = body.encode()
                self.send_response(status)
                self.send_header("Content-Type", CONTENT_TYPE)
                self.send_header("Content-Length", str(len(data)))
                self.send_header("Cache-Control", "no-store")
                for k, v in (headers or {}).items():
                    self.send_header(k, v)
                self.end_headers()
                self.wfile.write(data)

            def log_message(self, format, *args) -> None:
                return  # no access log: keeps headers and paths out of worker logs

        self.httpd = ThreadingHTTPServer((host, port), Handler)
        self.httpd.daemon_threads = True
        self.thread = threading.Thread(
            target=self.httpd.serve_forever, name="metrics-server", daemon=True
        )

    @property
    def port(self) -> int:
        return self.httpd.server_address[1]

    def start(self) -> MetricsServer:
        self.thread.start()
        return self

    def stop(self) -> None:
        self.httpd.shutdown()
        self.httpd.server_close()
        self.thread.join(timeout=5)
