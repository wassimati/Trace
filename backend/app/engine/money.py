"""Cost arithmetic of the engine, one implementation per money representation. ENG-01.

The scheduling core never touches money directly; it asks a tariff for every fee and adds
the answers. Two tariffs exist:

* `EuroTariff` (v1 `World`): the float-euro expressions the engine has always used, in the
  same order, so every v1 result (and the independent golden oracle) is byte-for-byte
  unchanged.
* `MinorTariff` (`WorldSnapshotV2`): integer minor units of the snapshot currency. The only
  fractional term is deadhead distance x per-km rate. It is accumulated exactly as a
  `Decimal` (the distance's shortest decimal representation) and rounded **once per plan**
  to the nearest minor unit, half to even. Per-leg rounding would make the total depend on
  how a route is split into legs. No binary float ever enters a v2 amount.
"""

from __future__ import annotations

from decimal import ROUND_HALF_EVEN, Decimal
from typing import Protocol

from app.domain.v2.snapshot import CostModelV2
from app.domain.world import CostModel

Amount = float | int | Decimal


class Tariff(Protocol):
    def zero(self) -> Amount: ...
    def reassign(self) -> Amount: ...
    def transfer(self) -> Amount: ...
    def hold(self) -> Amount: ...
    def deadhead(self, distance_km: float) -> Amount: ...
    def unfulfilled(self, critical: bool) -> Amount: ...
    def late(self, critical: bool, minutes: int) -> Amount: ...
    def settle(self, amount: Amount) -> Amount:
        """Final rounding of an accumulated action cost."""
        ...


class EuroTariff:
    """v1: float euros, exactly the historical arithmetic."""

    def __init__(self, costs: CostModel) -> None:
        self.c = costs

    def zero(self) -> float:
        return 0.0

    def reassign(self) -> float:
        return self.c.reassign_eur

    def transfer(self) -> float:
        return self.c.transfer_eur

    def hold(self) -> float:
        return self.c.hold_eur

    def deadhead(self, distance_km: float) -> float:
        return distance_km * self.c.deadhead_per_km_eur

    def unfulfilled(self, critical: bool) -> float:
        return self.c.critical_unfulfilled_eur if critical else self.c.standard_unfulfilled_eur

    def late(self, critical: bool, minutes: int) -> float:
        if critical:
            return self.c.critical_late_base_eur + self.c.critical_late_per_min_eur * minutes
        return self.c.standard_late_base_eur + self.c.standard_late_per_min_eur * minutes

    def settle(self, amount: Amount) -> float:
        return round(amount, 2)


class MinorTariff:
    """v2: integer minor units; deadhead accumulated exactly, rounded once (half even)."""

    def __init__(self, costs: CostModelV2) -> None:
        self.c = costs
        self.currency = costs.currency

    def zero(self) -> int:
        return 0

    def reassign(self) -> int:
        return self.c.reassign

    def transfer(self) -> int:
        return self.c.transfer

    def hold(self) -> int:
        return self.c.hold

    def deadhead(self, distance_km: float) -> Decimal:
        # repr() gives the shortest decimal string that round-trips: 12.3 -> Decimal("12.3"),
        # never the binary expansion 12.300000000000000710542735760100185871124267578125.
        return Decimal(repr(distance_km)) * self.c.deadhead_per_km

    def unfulfilled(self, critical: bool) -> int:
        return self.c.critical_unfulfilled if critical else self.c.standard_unfulfilled

    def late(self, critical: bool, minutes: int) -> int:
        if critical:
            return self.c.critical_late_base + self.c.critical_late_per_min * minutes
        return self.c.standard_late_base + self.c.standard_late_per_min * minutes

    def positioning_late(self, minutes: int) -> int:
        """ENG-07: a missed positioning deadline (only called when minutes > 0)."""
        return self.c.positioning_late_base + self.c.positioning_late_per_min * minutes

    def settle(self, amount: Amount) -> int:
        if isinstance(amount, float):  # defensive: a float here is a programming error
            raise TypeError("float money in the minor-unit path")
        return int(Decimal(amount).quantize(Decimal(1), rounding=ROUND_HALF_EVEN))
