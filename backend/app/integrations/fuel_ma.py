"""Morocco: no official station-level fuel price data exists (ADR 0010), so there is no
adapter and no source. TRACE offers one labelled reference value for demos and tests.

The value below is a SYNTHETIC placeholder chosen by TRACE. It is not derived from any
published price, it is not observed, and it must never be presented as a Moroccan price. Its
`origin` is FIXTURE and `synthetic` is true; a status for Morocco is never "OK" (see
`runner.fixture_status`). A tenant that needs a real Moroccan value supplies its own (for
example its fuel-card contract price) through a future import, labelled as such.
"""

from __future__ import annotations

from datetime import UTC, datetime

from app.domain.v2.integrations import FuelPriceObservation, FuelType
from app.integrations.models import FuelObservationRecord, ObservationOrigin, PriceKind

FIXTURE_SOURCE = "trace-synthetic-fixture"
FIXTURE_LICENCE = "SYNTHETIC TRACE fixture - not an observed price"
"""Both strings travel in the shared `FuelPriceObservation` (`source`, `licence`), so an API
consumer sees the label even though the contract has no `origin` field yet (D-74)."""
FIXTURE_DEFINED_AT = datetime(2026, 12, 5, tzinfo=UTC)
"""When TRACE wrote the placeholder. Used as `observed_at` (required by the contract) so the
value never looks fresh: stamping it with the request time would make it look like a live
observation."""
REFERENCE_PRICE_MILLI = 12_000
"""12.000 MAD per litre: a round synthetic placeholder, not a market price."""
NOTE = "FIXTURE: synthetic reference value, not observed; Morocco has no open price source"


def morocco_reference_value() -> FuelObservationRecord:
    """The Moroccan diesel reference value, stamped with the fixed `FIXTURE_DEFINED_AT` (when
    the placeholder was written, not an observation time of any real price)."""
    return FuelObservationRecord(
        observation=FuelPriceObservation(
            source=FIXTURE_SOURCE,
            licence=FIXTURE_LICENCE,
            country="MA",
            fuel_type=FuelType.DIESEL,
            price_per_litre_milli=REFERENCE_PRICE_MILLI,
            currency="MAD",
            observed_at=FIXTURE_DEFINED_AT,
        ),
        origin=ObservationOrigin.FIXTURE,
        price_kind=PriceKind.REFERENCE,
        source_id=FIXTURE_SOURCE,
        synthetic=True,
        note=NOTE,
    )
