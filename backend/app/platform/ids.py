"""Identifiers and request correlation."""

from __future__ import annotations

import re
import secrets
import uuid
from contextvars import ContextVar

_CORRELATION: ContextVar[str | None] = ContextVar("trace_correlation_id", default=None)
_SAFE = re.compile(r"^[A-Za-z0-9._-]{1,64}$")


def new_id() -> uuid.UUID:
    """Random UUID (v4) for platform rows. Snapshot entities keep human-readable EntityIds."""
    return uuid.uuid4()


def correlation_id(incoming: str | None = None) -> str:
    """Accept a well-formed incoming X-Correlation-ID, otherwise mint one; bind it to the
    current context so logs and jobs carry it."""
    value = incoming if incoming and _SAFE.match(incoming) else "c-" + secrets.token_hex(8)
    _CORRELATION.set(value)
    return value


def current_correlation_id() -> str | None:
    return _CORRELATION.get()
