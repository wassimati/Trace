"""Render docs/contracts/ENDPOINT_CATALOG.md from backend/app/api/v2/catalog.py (drift-checked).

cd backend && uv run python ../scripts/export_endpoint_catalog.py
"""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from app.api.v2.catalog import ENDPOINTS  # noqa: E402

OUT = ROOT / "docs/contracts/ENDPOINT_CATALOG.md"


def _name(model) -> str:
    if model is None:
        return "—"
    return getattr(model, "__name__", None) or str(model).replace("typing.", "")


def render() -> str:
    lines = [
        "# API v2 endpoint catalog (generated — do not edit)",
        "",
        "Source: `backend/app/api/v2/catalog.py`. Regenerate with",
        "`cd backend && uv run python ../scripts/export_endpoint_catalog.py`; CI fails on drift.",
        "Schemas: `docs/contracts/openapi.json` (components) and `web/src/api/generated/openapi.ts`.",  # noqa: E501
        "",
        "Rules for every v2 endpoint:",
        "",
        "- Prefix `/api/v2`. The v1 `/api/...` routes and demo sessions are unchanged.",
        "- Authentication: BFF session cookie (TEN-02). `401` without a session; `403` without the",
        "  permission, outside the member's site scope, or above their approval limit.",
        "- Another organization's resource answers `404` (never `403`), so ids cannot be probed.",
        "- Errors use the v1 `ApiError` body `{error: {code, message, details}}`.",
        "- Planned endpoints answer `501 NOT_IMPLEMENTED` with `details.ticket` and",
        "  `details.owner`. With `TRACE_FEATURE_API_V2` off, every v2 route answers `503 DISABLED`.",  # noqa: E501
        "- Pagination: `?limit=` (default 50, max 200) and `?cursor=`. The response is",
        "  `Page{items, next_cursor}`, newest first.",
        "- Async work answers `202` with a `JobView`. Replaying the same idempotency key answers",
        "  `200` with the existing job; reusing a key with a different body answers `409`.",
        "",
        "| Method | Path | Permission | Request | Response | Success | Errors | Paginated | Idempotency | Preconditions | Ticket / owner | Status |",  # noqa: E501
        "|---|---|---|---|---|---|---|---|---|---|---|---|",
    ]
    for e in ENDPOINTS:
        errors = ", ".join(
            str(c) for c in (*e.errors, *(() if e.status == "IMPLEMENTED" else (501,)))
        )
        lines.append(
            f"| {e.method} | `/api/v2{e.path}` | {e.permission or '—'} | {_name(e.request)} | "
            f"{_name(e.response)} | {e.success} | {errors or '—'} | {'yes' if e.paginated else 'no'} | "  # noqa: E501
            f"{e.idempotent or '—'} | {e.preconditions or '—'} | {e.ticket} / {e.owner} | {e.status} |"  # noqa: E501
        )
    implemented = sum(1 for e in ENDPOINTS if e.status == "IMPLEMENTED")
    lines += [
        "",
        f"{len(ENDPOINTS)} endpoints: {implemented} implemented, {len(ENDPOINTS) - implemented} planned.",  # noqa: E501
        "",
    ]
    return "\n".join(lines)


def main() -> int:
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(render(), encoding="utf-8")
    print(f"wrote {OUT.relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
