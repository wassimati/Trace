"""Re-run a stored recover analysis from its replay record (ENG-02, D-91) and compare.

    cd backend
    uv run --group platform python ../scripts/replay_analysis.py <org_id> <analysis_id>

AI-assisted analyses replay from their stored model replies: no provider, no request, no quota.
Read-only (nothing is written). Uses TRACE_DATABASE_URL (app role, RLS) from <repo>/.env.
"""

from __future__ import annotations

import sys
from pathlib import Path
from uuid import UUID

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))


def main(argv: list[str]) -> int:
    if len(argv) != 2:
        print(__doc__)
        return 2
    from app.config import get_settings
    from app.platform.db import make_engine
    from app.platform.replay import ReplayUnavailable, replay_analysis

    url = get_settings().trace_database_url
    if url is None:
        print("TRACE_DATABASE_URL is not set")
        return 2
    try:
        engine = make_engine(url.get_secret_value(), pool_size=1)
        out = replay_analysis(engine, UUID(argv[0]), UUID(argv[1])).outcome
    except ReplayUnavailable as exc:
        print(f"replay unavailable: {exc}")
        return 1
    print(f"{out.status}: {out.label} (model calls {out.model_calls})")
    for line in out.differences[:20]:
        print("  -", line)
    return 0 if out.status == "IDENTICAL" else 1


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
