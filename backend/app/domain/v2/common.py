"""Shared v2 primitives: frozen base, money, quantities, temperature, UTC timestamps.

Conventions (docs/architecture/data-model.md):
* Timestamps are timezone-aware and normalised to UTC. Engine time stays integer minutes
  from the snapshot `epoch`.
* Money is an integer amount of minor units (cents) plus an ISO 4217 currency code. Never
  floats.
* Load quantities carry pallets (always) plus optional kg and m³.
"""

from __future__ import annotations

from datetime import UTC, datetime
from decimal import Decimal
from typing import Annotated, Self

from pydantic import (
    AfterValidator,
    BaseModel,
    ConfigDict,
    Field,
    StringConstraints,
    model_validator,
)

from app.domain.world import EntityId  # same identifier rule as v1

__all__ = ["EntityId", "Money", "Quantity", "TemperatureRange", "UtcDatetime", "V2Model"]


def _utc(value: datetime) -> datetime:
    if value.tzinfo is None or value.utcoffset() is None:
        raise ValueError("timestamp must be timezone-aware")
    return value.astimezone(UTC)


UtcDatetime = Annotated[datetime, AfterValidator(_utc)]
"""Timezone-aware timestamp, stored and serialised in UTC."""

CurrencyCode = Annotated[str, StringConstraints(pattern=r"^[A-Z]{3}$", strict=True)]
CountryCode = Annotated[str, StringConstraints(pattern=r"^[A-Z]{2}$", strict=True)]
Permission = Annotated[str, StringConstraints(pattern=r"^[a-z_]+:[a-z_]+$", strict=True)]


class V2Model(BaseModel):
    """Base for every v2 contract: immutable, unknown fields rejected."""

    model_config = ConfigDict(frozen=True, extra="forbid", use_attribute_docstrings=True)


class Money(V2Model):
    amount_minor: Annotated[int, Field(strict=True)]
    """Integer minor units (e.g. cents). May be negative for deltas."""
    currency: CurrencyCode = "EUR"


class Quantity(V2Model):
    pallets: Annotated[int, Field(ge=0, le=60, strict=True)]
    weight_kg: Annotated[int, Field(ge=0, le=60_000, strict=True)] | None = None
    volume_m3: Annotated[Decimal, Field(ge=0, le=200, max_digits=6, decimal_places=3)] | None = None


class TemperatureRange(V2Model):
    min_c: Annotated[Decimal, Field(ge=-40, le=40, max_digits=4, decimal_places=1)]
    max_c: Annotated[Decimal, Field(ge=-40, le=40, max_digits=4, decimal_places=1)]

    @model_validator(mode="after")
    def _order(self) -> Self:
        if self.max_c < self.min_c:
            raise ValueError("max_c must not be below min_c")
        return self
