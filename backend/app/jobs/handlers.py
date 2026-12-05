"""Job handlers. Only `smoke.echo` exists in the foundation: every other kind fails explicitly
with NOT_IMPLEMENTED (never a fake success) until its ticket lands."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from app.domain.v2.jobs import JobKind


class Cancelled(Exception):
    pass


class JobContext:
    def __init__(self, report: Callable[[float, str], bool]) -> None:
        self._report = report

    def progress(self, fraction: float, message: str = "") -> None:
        """Records progress and raises Cancelled if cancellation was requested."""
        if not self._report(fraction, message):
            raise Cancelled


class NotImplementedJob(Exception):
    pass


def smoke_echo(ctx: JobContext, payload: dict[str, Any]) -> dict[str, Any]:
    steps = int(payload.get("steps", 2))
    for i in range(1, steps + 1):
        ctx.progress(i / (steps + 1), f"step {i}/{steps}")
    if payload.get("fail"):
        raise RuntimeError("requested failure")
    return {"echo": payload.get("message", ""), "steps": steps}


HANDLERS: dict[str, Callable[[JobContext, dict[str, Any]], dict[str, Any]]] = {
    JobKind.SMOKE_ECHO.value: smoke_echo,
}
