"""Import validation, provider status and fuel price contracts."""

from __future__ import annotations

from datetime import date
from enum import StrEnum
from typing import Annotated

from pydantic import Field, HttpUrl

from app.domain.v2.analysis import SnapshotHash
from app.domain.v2.common import CountryCode, CurrencyCode, EntityId, UtcDatetime, V2Model


class IssueSeverity(StrEnum):
    ERROR = "ERROR"
    WARNING = "WARNING"


class ValidationIssue(V2Model):
    code: str = Field(pattern=r"^[A-Z][A-Z0-9_]{2,47}$")
    severity: IssueSeverity
    path: str = Field(max_length=120)
    """Location in the snapshot, e.g. "legs[3].vehicle_id"."""
    entity_id: EntityId | None = None
    message: str = Field(max_length=300)


class ImportValidationReport(V2Model):
    valid: bool
    """True when there is no ERROR (warnings allowed)."""
    errors: Annotated[int, Field(ge=0, strict=True)]
    warnings: Annotated[int, Field(ge=0, strict=True)]
    issues: tuple[ValidationIssue, ...]
    snapshot_hash: SnapshotHash | None = None
    """Set only for a valid snapshot."""
    counts: dict[str, int] = Field(default_factory=dict)


class ProviderState(StrEnum):
    OK = "OK"
    DEGRADED = "DEGRADED"
    DISABLED = "DISABLED"
    UNCONFIGURED = "UNCONFIGURED"


class ProviderStatus(V2Model):
    provider: str = Field(min_length=1, max_length=40)
    capability: str = Field(min_length=1, max_length=40)
    state: ProviderState
    checked_at: UtcDatetime
    detail: str = Field(default="", max_length=200)
    """Never contains secrets or raw provider error text."""


class FuelType(StrEnum):
    DIESEL = "DIESEL"
    HVO = "HVO"
    LNG = "LNG"
    ADBLUE = "ADBLUE"


class FuelPriceObservation(V2Model):
    source: str = Field(min_length=1, max_length=60)
    source_url: HttpUrl | None = None
    licence: str = Field(min_length=1, max_length=60)
    country: CountryCode
    station_ref: str | None = Field(default=None, max_length=60)
    site_id: EntityId | None = None
    fuel_type: FuelType
    price_per_litre_milli: Annotated[int, Field(gt=0, strict=True)]
    """Thousandths of the currency unit per litre (1.759 EUR/l -> 1759)."""
    currency: CurrencyCode
    observed_at: UtcDatetime
    valid_for: date | None = None
