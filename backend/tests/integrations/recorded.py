"""Replay of the RECORDED France response (fixtures/fr_records_recorded_48_2026-12-06.*).

The body is a real upstream answer saved byte for byte on 2026-12-06 (provenance in the
`.meta.json` next to it). `RecordedFetch` serves it only for exactly the request it was
recorded with and fails on anything else, so a test can never silently go live or replay a
different query. Prices are of that date, not current.
"""

from __future__ import annotations

import json
from pathlib import Path

from app.integrations.fuel_fr import FranceFuelAdapter
from app.integrations.http import FetchRequest, FetchResponse
from app.integrations.runner import ProviderRunner
from app.integrations.sources import FR_FUEL

FIXTURES = Path(__file__).parent / "fixtures"
FR_RECORDED_META = json.loads(
    (FIXTURES / "fr_records_recorded_48_2026-12-06.meta.json").read_text(encoding="utf-8")
)
FR_RECORDED_BODY = (FIXTURES / FR_RECORDED_META["body_file"]).read_bytes()
FR_RECORDED_DEPARTEMENT = "48"
FR_RECORDED_COUNT = 37


class RecordedFetch:
    def __init__(self) -> None:
        self.requests: list[FetchRequest] = []

    def __call__(self, request: FetchRequest) -> FetchResponse:
        self.requests.append(request)
        if (
            request.url != FR_RECORDED_META["url"]
            or dict(request.params) != (FR_RECORDED_META["params"])
        ):
            raise AssertionError(f"no recording for this request: {request.params}")
        return FetchResponse(FR_RECORDED_META["http_status"], FR_RECORDED_BODY)


def refresh_france_from_recording(runner: ProviderRunner) -> RecordedFetch:
    """One France refresh through the real adapter and runner, fed by the recording."""
    fetch = RecordedFetch()
    adapter = FranceFuelAdapter(fetch)
    assert adapter.source_id == FR_FUEL.source_id
    runner.refresh_fuel(
        "fuel-fr", adapter.source_id, lambda: adapter.fetch_diesel([FR_RECORDED_DEPARTEMENT])
    )
    return fetch
