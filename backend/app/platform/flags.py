"""Feature flags (environment, read once per Settings). Every new capability is off by default,
so the anonymous demo profile never depends on platform infrastructure."""

from __future__ import annotations

from enum import StrEnum

from app.config import Settings


class Flag(StrEnum):
    API_V2 = "api_v2"
    METRICS = "metrics"


def enabled(settings: Settings, flag: Flag) -> bool:
    return {
        Flag.API_V2: settings.trace_feature_api_v2,
        Flag.METRICS: settings.trace_metrics_enabled,
    }[flag]
