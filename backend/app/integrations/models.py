"""Internal typed records produced by providers (not public API contracts).

`FuelObservationRecord` wraps the shared v2 contract `FuelPriceObservation` (no second field
name for its concepts) and adds what the contract cannot express yet: `origin` (observed open
data vs. FIXTURE), `price_kind` (pump vs. card) and the attribution the licence requires. The
proposal to add `origin` and `price_kind` to the contract is in docs/architecture/integrations.md.

Money: the contract stores a price per litre in thousandths of the currency unit
(`price_per_litre_milli`, integer) with an explicit ISO 4217 currency on every observation.
No currency conversion happens anywhere in this package.
"""

from __future__ import annotations

from enum import StrEnum
from typing import Annotated

from pydantic import Field, model_validator

from app.domain.v2.common import EntityId, UtcDatetime, V2Model
from app.domain.v2.integrations import FuelPriceObservation


class ObservationOrigin(StrEnum):
    OPEN_DATA = "OPEN_DATA"
    """Read from a registered source whose licence is verified."""
    ROUTING_ENGINE = "ROUTING_ENGINE"
    """Computed by a self-hosted routing engine from open map data (geo tier 2)."""
    FIXTURE = "FIXTURE"
    """A value written by TRACE for demos or tests. Never an observation of the real world."""


class PriceKind(StrEnum):
    PUMP = "PUMP"
    """Publicly displayed station price, taxes included."""
    CARD = "CARD"
    """A fuel-card price. No source provides it; reserved so it is never mixed with PUMP."""
    REFERENCE = "REFERENCE"
    """A labelled reference value (FIXTURE): neither displayed at a pump nor paid by anyone."""


class FuelObservationRecord(V2Model):
    observation: FuelPriceObservation
    origin: ObservationOrigin
    price_kind: PriceKind
    source_id: str = Field(min_length=1, max_length=60)
    attribution: str | None = Field(default=None, max_length=400)
    synthetic: bool = False
    note: str = Field(default="", max_length=200)

    @model_validator(mode="after")
    def _labels(self) -> FuelObservationRecord:
        if self.origin is ObservationOrigin.FIXTURE and not (
            self.note and self.synthetic and self.price_kind is PriceKind.REFERENCE
        ):
            raise ValueError("a FIXTURE value is synthetic, REFERENCE, and says it is not observed")
        if self.origin is not ObservationOrigin.FIXTURE and (
            self.synthetic or self.price_kind is PriceKind.REFERENCE
        ):
            raise ValueError("only a FIXTURE value may be synthetic or REFERENCE")
        if self.origin is ObservationOrigin.OPEN_DATA and not self.attribution:
            raise ValueError("open data needs the attribution its licence requires")
        return self


class LaneObservation(V2Model):
    """One directed travel-matrix cell computed by a routing provider. It becomes a tier-1
    `Lane` only when a snapshot is compiled from it (not implemented here)."""

    origin_site: EntityId
    destination_site: EntityId
    travel_min: Annotated[int, Field(ge=1, le=10_000, strict=True)]
    """Rounded up from the provider's seconds (a 61 s drive is 2 minutes)."""
    distance_m: Annotated[int, Field(ge=0, le=5_000_000, strict=True)]
    origin: ObservationOrigin
    source_id: str = Field(min_length=1, max_length=60)
    profile: str = Field(min_length=1, max_length=40)
    observed_at: UtcDatetime
    attribution: str = Field(min_length=1, max_length=200)
