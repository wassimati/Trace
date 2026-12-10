"""Spain: station fuel prices - registered, DISABLED.

The candidate source is the ministry's public REST price service (ADR 0010). On 2026-12-05 its
licence could not be confirmed on an official page and the service itself answered HTTP 503
(details in `sources.ES_FUEL.evidence`). Per PLT-09 an unverified source does not run: this
adapter makes no network call and no parser exists, because the response format could not be
confirmed either. Enabling it needs (1) the licence read on the publisher's page and recorded
in the registry, (2) the response format confirmed, (3) a parser with fixture tests.
"""

from __future__ import annotations

from app.integrations.fuel_fr import FuelFetchResult
from app.integrations.http import Fetch
from app.integrations.sources import ES_FUEL, require_enabled


class SpainFuelAdapter:
    provider = "fuel-es"
    capability = "fuel_prices"
    source_id = ES_FUEL.source_id

    def __init__(self, fetch: Fetch) -> None:
        self._fetch = fetch

    def fetch_diesel(self) -> FuelFetchResult:
        require_enabled(self.source_id)  # raises SourceDisabled while unverified
        raise NotImplementedError("Spain parser not written: format unconfirmed (PLT-09)")
