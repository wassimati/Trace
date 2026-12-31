"""Deterministic synthetic WorldSnapshotV2 generator (fixtures, scale tests, demos).

`generate(seed, vehicles)` always returns the same snapshot for the same arguments (no clock,
no global random state). Structure: 4 hubs, 3 customers per hub, a lane matrix, one leg per
vehicle; every fifth vehicle runs a hub-to-hub linehaul whose shipment transfers to the next
vehicle's delivery leg (cross-dock connections). Synthetic data only.
"""

from __future__ import annotations

import random
from datetime import UTC, datetime

from app.domain.v2.common import Quantity
from app.domain.v2.snapshot import (
    DriverV2,
    Lane,
    LegV2,
    ShipmentV2,
    Site,
    SourceWatermark,
    VehicleV2,
    WatermarkSource,
    WorldSnapshotV2,
)
from app.domain.world import LocationKind, Priority, VehicleType

EPOCH = datetime(2026, 12, 6, 23, 0, tzinfo=UTC)  # 00:00 Europe/Paris on 2026-12-07
HUBS = 4
CUSTOMERS_PER_HUB = 3


def _hub(h: int) -> str:
    return f"H-{h + 1}"


def _customer(h: int, k: int) -> str:
    return f"C-{h * CUSTOMERS_PER_HUB + k + 1:02d}"


def generate(seed: int = 7, vehicles: int = 50) -> WorldSnapshotV2:
    if vehicles < 2:
        raise ValueError("need at least 2 vehicles")
    rng = random.Random(seed)
    sites = [Site(id=_hub(h), name=f"Hub {h + 1}", kind=LocationKind.HUB) for h in range(HUBS)]
    sites += [
        Site(id=_customer(h, k), name=f"Customer {_customer(h, k)}", kind=LocationKind.CUSTOMER)
        for h in range(HUBS)
        for k in range(CUSTOMERS_PER_HUB)
    ]
    travel: dict[tuple[str, str], int] = {}
    lanes: list[Lane] = []

    def lane(a: str, b: str, minutes: int) -> None:
        for o, d in ((a, b), (b, a)):
            travel[(o, d)] = minutes
            lanes.append(
                Lane(origin=o, destination=d, travel_min=minutes, distance_km=minutes * 0.9)
            )

    for a in range(HUBS):
        for b in range(a + 1, HUBS):
            lane(_hub(a), _hub(b), 60 + 30 * (b - a))
        for k in range(CUSTOMERS_PER_HUB):
            lane(_hub(a), _customer(a, k), 30 + 10 * k)

    fleet: list[VehicleV2] = []
    crew: list[DriverV2] = []
    legs: list[LegV2] = []
    shipments: list[ShipmentV2] = []
    transfer_into: dict[int, str] = {}  # vehicle index -> transfer shipment id it delivers

    for i in range(vehicles):
        home = _hub(i % HUBS)
        reefer = i % 3 == 0
        fleet.append(
            VehicleV2(
                id=f"V-{i + 1:03d}",
                type=VehicleType.REEFER if reefer else VehicleType.DRY,
                capacity=Quantity(pallets=rng.choice((18, 24, 26, 33))),
                site_id=home,
                cost_per_km_minor=rng.choice((95, 110, 125)),
            )
        )
        crew.append(
            DriverV2(
                id=f"D-{i + 1:03d}",
                name=f"Driver {i + 1}",
                home_site_id=home,
                shift_start=300,
                shift_end=1020,
            )
        )

    for i in range(vehicles):
        v, d, home = fleet[i], crew[i], _hub(i % HUBS)
        if i % 5 == 0 and i + 1 < vehicles:
            nxt = _hub((i + 1) % HUBS)
            sid, lid = f"TS-{i + 1:03d}", f"LH-{i + 1:03d}"
            both_reefer = v.type == VehicleType.REEFER and fleet[i + 1].type == VehicleType.REEFER
            legs.append(
                LegV2(
                    id=lid,
                    origin=home,
                    destination=nxt,
                    vehicle_id=v.id,
                    driver_id=d.id,
                    planned_dep=330 + (i % 4) * 5,
                    load_min=20,
                    travel_min=travel[(home, nxt)],
                    unload_min=20,
                    shipment_ids=(sid,),
                )
            )
            transfer_into[i + 1] = sid
            shipments.append(
                ShipmentV2(
                    id=sid,
                    quantity=Quantity(pallets=rng.randint(2, 8)),
                    requires_reefer=both_reefer,
                    priority=Priority.CRITICAL if i % 10 == 0 else Priority.STANDARD,
                    deadline=0,
                    leg_ids=(lid, f"DL-{i + 2:03d}"),
                )
            )
            continue
        k = i % CUSTOMERS_PER_HUB
        cust = _customer(i % HUBS, k)
        dep = 600 + (i % 6) * 15 if i in transfer_into else 420 + (i % 10) * 12
        sid, lid = f"DS-{i + 1:03d}", f"DL-{i + 1:03d}"
        carried = (sid,) + ((transfer_into[i],) if i in transfer_into else ())
        unload = 15
        legs.append(
            LegV2(
                id=lid,
                origin=home,
                destination=cust,
                vehicle_id=v.id,
                driver_id=d.id,
                planned_dep=dep,
                load_min=20,
                travel_min=travel[(home, cust)],
                unload_min=unload,
                shipment_ids=carried,
            )
        )
        deadline = dep + travel[(home, cust)] + unload + rng.choice((30, 45, 60, 90))
        shipments.append(
            ShipmentV2(
                id=sid,
                quantity=Quantity(pallets=rng.randint(2, 10)),
                requires_reefer=v.type == VehicleType.REEFER and rng.random() < 0.7,
                priority=Priority.CRITICAL if rng.random() < 0.2 else Priority.STANDARD,
                deadline=deadline,
                leg_ids=(lid,),
            )
        )
        if i in transfer_into:  # the transfer shipment's deadline follows its final leg
            idx = next(n for n, s in enumerate(shipments) if s.id == transfer_into[i])
            shipments[idx] = shipments[idx].model_copy(update={"deadline": deadline})

    return WorldSnapshotV2(
        snapshot_id=f"generated-s{seed}-v{vehicles}",
        synthetic=True,
        name=f"Generated network (seed {seed}, {vehicles} vehicles)",
        epoch=EPOCH,
        sites=tuple(sites),
        lanes=tuple(lanes),
        vehicles=tuple(fleet),
        drivers=tuple(crew),
        legs=tuple(legs),
        shipments=tuple(shipments),
        watermarks=(
            SourceWatermark(
                source=WatermarkSource.GENERATOR,
                name=f"snapshot_generator seed={seed}",
                observed_at=EPOCH,
                record_count=len(fleet) + len(legs) + len(shipments),
            ),
        ),
    )
