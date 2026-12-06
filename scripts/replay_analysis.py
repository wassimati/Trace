"""Replay a stored recover analysis without calling any model (ENG-02).

    TRACE_DATABASE_URL=<app role url> uv run --directory backend --group platform \\
        python ../scripts/replay_analysis.py --tenant <org uuid> --analysis <analysis uuid>

Re-runs the deterministic workflow from the replay record stored with the analysis and compares
it with the stored result (app.platform.replay). Read-only: writes nothing, emits nothing.
Prints a JSON outcome (no secrets). Exit code: 0 IDENTICAL, 1 DIFFERENT, 3 RESIMULATED (the
engine version changed: the output is a new computation, not the original), 2 unavailable.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import uuid
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1] / "backend"
sys.path.insert(0, str(BACKEND))

EXIT = {"IDENTICAL": 0, "DIFFERENT": 1, "RESIMULATED": 3}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--tenant", required=True, type=uuid.UUID)
    parser.add_argument("--analysis", required=True, type=uuid.UUID)
    args = parser.parse_args(argv)
    url = os.environ.get("TRACE_DATABASE_URL")
    if not url:
        print("Set TRACE_DATABASE_URL (the app role URL).", file=sys.stderr)
        return 2

    from app.platform.db import make_engine
    from app.platform.replay import ReplayUnavailable, replay_analysis

    engine = make_engine(url, pool_size=1)
    try:
        replay = replay_analysis(engine, args.tenant, args.analysis)
    except ReplayUnavailable as exc:
        print(json.dumps({"status": "UNAVAILABLE", "reason": exc.reason, "message": exc.message}))
        return 2
    finally:
        engine.dispose()
    print(json.dumps(replay.outcome.model_dump(mode="json"), indent=2))
    return EXIT[replay.outcome.status.value]


if __name__ == "__main__":
    sys.exit(main())
