"""Export the FastAPI OpenAPI schema to docs/contracts/openapi.json.

cd backend && uv run python ../scripts/export_openapi.py          # write
cd backend && uv run python ../scripts/export_openapi.py --check  # CI drift check
"""

from __future__ import annotations

import sys

from _common import OPENAPI, openapi_text


def main() -> int:
    text = openapi_text()
    if "--check" in sys.argv:
        if not OPENAPI.exists() or OPENAPI.read_text() != text:
            print("openapi.json is out of date. Run `make contracts` and commit the result.")
            return 1
        print("openapi.json is up to date.")
        return 0
    OPENAPI.write_text(text)
    print(f"wrote {OPENAPI.relative_to(OPENAPI.parents[2])}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
