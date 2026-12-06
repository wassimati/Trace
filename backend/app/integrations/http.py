"""Bounded HTTP GET for adapters, injectable for tests.

Adapters receive a `Fetch` callable. Tests pass a fake that returns recorded or synthetic
bodies, so no test and no CI job makes a network call. The production implementation
(`make_httpx_fetch()`): one GET, a hard timeout, a response size cap, redirects not followed,
no retries (the runner's next scheduled refresh is the retry).

`timeout_s` bounds the whole request: httpx timeouts apply per connect/read/write operation,
so a server dripping one small chunk at a time would otherwise never time out. The body loop
also checks a wall-clock deadline.
"""

from __future__ import annotations

import time
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field

from app.integrations.errors import IntegrationError, ProviderErrorCode

DEFAULT_TIMEOUT_S = 10.0
MAX_TIMEOUT_S = 30.0
DEFAULT_MAX_BYTES = 2_000_000
MAX_BYTES_LIMIT = 10_000_000


@dataclass(frozen=True)
class FetchRequest:
    url: str
    params: Mapping[str, str] = field(default_factory=dict)
    timeout_s: float = DEFAULT_TIMEOUT_S
    max_bytes: int = DEFAULT_MAX_BYTES

    def __post_init__(self) -> None:
        if not 0 < self.timeout_s <= MAX_TIMEOUT_S:
            raise ValueError("timeout_s out of range")
        if not 0 < self.max_bytes <= MAX_BYTES_LIMIT:
            raise ValueError("max_bytes out of range")


@dataclass(frozen=True)
class FetchResponse:
    status: int
    body: bytes


Fetch = Callable[[FetchRequest], FetchResponse]


def check_status(response: FetchResponse) -> bytes:
    """Map a non-2xx status to a code; return the body otherwise."""
    if 200 <= response.status < 300:
        return response.body
    if 400 <= response.status < 500:
        raise IntegrationError(ProviderErrorCode.HTTP_4XX)
    if response.status >= 500:
        raise IntegrationError(ProviderErrorCode.HTTP_5XX)
    # 1xx/3xx: redirects are not followed, so the documented answer never arrived
    raise IntegrationError(ProviderErrorCode.UPSTREAM_ERROR)


def make_httpx_fetch(
    transport: object | None = None, *, clock: Callable[[], float] = time.monotonic
) -> Fetch:
    """Production fetch built on httpx. Streams the body and stops at `max_bytes` or at the
    `timeout_s` deadline. `transport` and `clock` are for tests only (an `httpx.MockTransport`;
    no network)."""
    import httpx

    def fetch(request: FetchRequest) -> FetchResponse:
        deadline = clock() + request.timeout_s
        try:
            with (
                httpx.Client(
                    timeout=request.timeout_s,
                    follow_redirects=False,
                    transport=transport,  # type: ignore[arg-type]
                ) as client,
                client.stream(
                    "GET",
                    request.url,
                    params=dict(request.params),
                    headers={"Accept": "application/json", "User-Agent": "TRACE-provider/1"},
                ) as response,
            ):
                declared = response.headers.get("content-length", "")
                if declared.isdigit() and int(declared) > request.max_bytes:
                    raise IntegrationError(ProviderErrorCode.RESPONSE_TOO_LARGE)
                chunks: list[bytes] = []
                size = 0
                for chunk in response.iter_bytes():
                    if clock() > deadline:
                        raise IntegrationError(ProviderErrorCode.TIMEOUT)
                    size += len(chunk)
                    if size > request.max_bytes:
                        raise IntegrationError(ProviderErrorCode.RESPONSE_TOO_LARGE)
                    chunks.append(chunk)
                return FetchResponse(status=response.status_code, body=b"".join(chunks))
        except httpx.TimeoutException:
            raise IntegrationError(ProviderErrorCode.TIMEOUT) from None
        except httpx.HTTPError:
            raise IntegrationError(ProviderErrorCode.NETWORK) from None

    return fetch
