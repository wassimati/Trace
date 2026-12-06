"""Create driver acknowledgement links from the command line (TEN-08, Aya 1).

    uv run python -m app.notifications --org <org uuid> --decision <decision uuid> \
        --driver D-01 --driver D-02 [--hours 24] [--base-url http://localhost:5173]

Prints one link per driver. The tokens are shown only here: TRACE keeps only their hash.
Needs TRACE_DATABASE_URL. There is no API endpoint for creating links yet (proposed in
docs/decisions.md, TEN-08); this command is the way to make them until the team agrees one.
"""

from __future__ import annotations

import argparse
from uuid import UUID

from app.config import get_settings
from app.notifications.links import DEFAULT_HOURS, AcknowledgementStore
from app.platform.db import make_engine, tenant_tx


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="python -m app.notifications", description=__doc__)
    p.add_argument("--org", type=UUID, required=True)
    p.add_argument("--decision", type=UUID, required=True)
    p.add_argument("--driver", action="append", required=True)
    p.add_argument("--hours", type=int, default=DEFAULT_HOURS)
    p.add_argument("--base-url", default="http://localhost:5173")
    args = p.parse_args(argv)

    settings = get_settings()
    if settings.trace_database_url is None:
        p.error("TRACE_DATABASE_URL is not set")
    engine = make_engine(settings.trace_database_url.get_secret_value(), pool_size=1)
    from sqlalchemy import text

    with tenant_tx(engine, args.org) as conn:  # the approver of the decision issues the links
        actor = conn.execute(
            text("SELECT approved_by FROM decisions WHERE id = :d ORDER BY sequence LIMIT 1"),
            {"d": args.decision},
        ).scalar_one_or_none()
    if actor is None:
        p.error("decision not found in this organization")
    links = AcknowledgementStore(engine).issue(
        args.org, args.decision, args.driver, actor=actor, hours=args.hours
    )
    base = args.base_url.rstrip("/")
    for link in links:
        until = f"{link.expires_at:%Y-%m-%d %H:%M} UTC"
        print(f"{link.driver_id}\t{base}/ack/{link.token}\t(until {until})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
