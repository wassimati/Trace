"""Validate contract examples against their Pydantic models and copy them to web mocks.

    cd backend && uv run python ../scripts/export_fixtures.py          # validate + copy
    cd backend && uv run python ../scripts/export_fixtures.py --check  # validate + diff only

docs/contracts/examples/ is the source; web/src/mocks/fixtures/ is a generated copy.
"""

from __future__ import annotations

import shutil
import sys

from _common import EXAMPLES, WEB_FIXTURES, load_manifest, resolve_model


def main() -> int:
    check = "--check" in sys.argv
    failures = 0
    for name, spec in load_manifest().items():
        src = EXAMPLES / name
        try:
            resolve_model(spec).validate_json(src.read_text())
        except Exception as exc:  # report every invalid example, then fail
            print(f"INVALID {name} ({spec}): {exc}")
            failures += 1
            continue
        dst = WEB_FIXTURES / name
        if check:
            if not dst.exists() or dst.read_bytes() != src.read_bytes():
                print(f"OUT OF SYNC {dst.name}. Run `make contracts`.")
                failures += 1
        else:
            WEB_FIXTURES.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(src, dst)
    if failures:
        return 1
    print(f"{len(load_manifest())} examples valid" + (" and in sync." if check else "; copied."))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
