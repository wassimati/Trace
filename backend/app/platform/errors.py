"""Shared typed errors for v2 code. The HTTP layer maps them to ApiError bodies.

A capability that is designed but not built raises `CapabilityUnavailable` (HTTP 501), and one
that is built but switched off raises `CapabilityDisabled` (HTTP 503). Neither ever returns
a fake success.
"""

from __future__ import annotations

from typing import Any


class TraceDomainError(Exception):
    status = 400
    code = "BAD_REQUEST"

    def __init__(self, message: str, **details: Any) -> None:
        super().__init__(message)
        self.message = message
        self.details = details


class Unauthorized(TraceDomainError):
    status, code = 401, "UNAUTHORIZED"


class NotFound(TraceDomainError):
    status, code = 404, "NOT_FOUND"


class Forbidden(TraceDomainError):
    status, code = 403, "FORBIDDEN"


class Conflict(TraceDomainError):
    status, code = 409, "CONFLICT"


class StaleSnapshot(Conflict):
    code = "STALE_SNAPSHOT"


class LeaseLost(Conflict):
    """A worker tried to write a job it no longer owns (fencing token changed)."""

    code = "LEASE_LOST"


class CapabilityUnavailable(TraceDomainError):
    status, code = 501, "NOT_IMPLEMENTED"


class CapabilityDisabled(TraceDomainError):
    status, code = 503, "DISABLED"
