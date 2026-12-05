"""Provider error codes. A status never carries raw exception text, response bodies or URLs
(a URL may hold a key in its query string): only one of these codes."""

from __future__ import annotations

from enum import StrEnum


class ProviderErrorCode(StrEnum):
    LICENCE_UNVERIFIED = "LICENCE_UNVERIFIED"
    """The source's licence is not confirmed: the adapter refuses to run."""
    NOT_CONFIGURED = "NOT_CONFIGURED"
    TIMEOUT = "TIMEOUT"
    NETWORK = "NETWORK"
    HTTP_4XX = "HTTP_4XX"
    HTTP_5XX = "HTTP_5XX"
    RESPONSE_TOO_LARGE = "RESPONSE_TOO_LARGE"
    PARSE_ERROR = "PARSE_ERROR"
    """The response did not have the documented upstream format."""
    UPSTREAM_ERROR = "UPSTREAM_ERROR"
    """The upstream answered with its own error (for example OSRM `code != "Ok"`)."""
    EMPTY_RESULT = "EMPTY_RESULT"
    INTERNAL = "INTERNAL"
    """An unexpected exception in TRACE code (details go to logs, not to the status)."""


class IntegrationError(Exception):
    """Raised by adapters. Carries only a code; the message is the code itself."""

    code: ProviderErrorCode = ProviderErrorCode.INTERNAL

    def __init__(self, code: ProviderErrorCode | None = None) -> None:
        if code is not None:
            self.code = code
        super().__init__(self.code.value)
