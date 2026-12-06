"""Deterministic temporal simulator — the production EnginePort implementation. SYS-03.

evaluate(world, incident, plan):
    state = apply_actions(fork(world))          # isolated working copy; base world untouched
    violations += validate_static(state)        # reefer, capacity, route, driver availability
    graph = build_dependency_graph(state)       # list of typed constraints per leg pair
    reject cycles; schedule legs in topological order (ties by planned_dep, id)
    check transfers against the outbound LOADING START; deadlines; cost model
    evidence events + causal paths; SimulationResult(origin=ENGINE)

Scheduling rule per leg (integer minutes):
    load_start = max(planned_dep - load_min,
                     vehicle.available_from, driver.shift_start,
                     previous vehicle activity end (+ turnaround after a SERVICE leg),
                     previous driver activity end + driver_gap,
                     planned_dep + hold - load_min,
                     incident repair end   [broken vehicle, if the leg would depart after `at`],
                     driver return         [absent driver, same condition; ENG-04],
                     site reopening        [site disruption: loading would start inside it])
arrival   = dep + travel_min (+ delay_min for a LEG_DELAY leg)
unload    = starts at arrival, or at the site reopening if arrival falls inside a closure
A vehicle that is not at the leg's origin is moved by an explicit DEADHEAD leg (`DH-<leg>`),
driven by the driver who brought it (FX-10), starting at max(vehicle end + turnaround,
driver end + gap). By default no turnaround follows a DEADHEAD arrival (FX-12 / OA-01);
`DeterministicEngine(turnaround_after_deadhead=True)` gives the alternative reading.
A repair of unknown duration cancels the broken vehicle's remaining legs; an absence of unknown
duration cancels the absent driver's remaining legs (and deadheads they would drive).
Lateness and unfulfilled shipments are soft penalties; only ViolationCodes are infeasible.
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Callable
from dataclasses import dataclass, field

from app.domain.actions import NoAction, PlanSource, RecoveryPlan
from app.domain.events import SimulationEventType as E
from app.domain.incident import (
    DriverUnavailableIncident,
    Incident,
    LegDelayIncident,
    SiteDisruptionIncident,
    VehicleBreakdownIncident,
    absent_driver_id,
    broken_vehicle_id,
)
from app.domain.results import (
    ConstraintViolation,
    LegOption,
    LegStatus,
    LegTiming,
    ResultOrigin,
    ScenarioMetrics,
    ShipmentOutcome,
    ShipmentStatus,
    SimulationResult,
    VehicleOption,
    ViolationCode,
)
from app.domain.world import LegKind, Priority, VehicleType, World
from app.engine.causal import EventLog, causal_paths, hhmm
from app.engine.graph import (
    build_dependency_graph,
    direct_schedule_order,
    find_cycle,
    schedule_order,
)
from app.engine.interventions import WorkingLeg, WorkingState, apply_actions, tariff_of
from app.engine.memo import ResultMemo, atom, items_key
from app.engine.memo import array as array_text
from app.engine.memo import canonical as canonical_text
from app.engine.memo import dumps as json_text
from app.engine.money import Amount
from app.engine.snapshot_input import SnapshotWorld
from app.engine.validator import validate_static
from app.recovery.ports import EngineInputError, UnknownEntityError

# Bump when a scheduling, validation or cost rule changes (results stop being comparable).
ENGINE_VERSION = "1.0.0"
NO_ACTION_PLAN_ID = "P-NO_ACTION"

# Binding-constraint priority when several terms give the same start time.
_BINDING_ORDER = (
    "INCIDENT_REPAIR",
    "INCIDENT_DRIVER",
    "INCIDENT_SITE",
    "HOLD",
    "VEHICLE_SEQUENCE",
    "DRIVER_SEQUENCE",
    "VEHICLE_AVAILABILITY",
    "DRIVER_SHIFT",
)


@dataclass
class Scheduled:
    leg: WorkingLeg
    load_start: int | None
    dep: int | None
    arrival: int | None
    unload_end: int | None
    binding: str | None = None
    cause_key: str | None = None
    slack_consumed: int = 0
    cancelled: bool = False
    deadhead: bool = False

    @property
    def delay(self) -> int:
        return 0 if self.dep is None else max(0, self.dep - self.leg.planned_dep)


@dataclass
class _Outcome:
    """A shipment outcome before money is expressed in a result unit."""

    fields: dict
    penalty: Amount
    cause_key: str | None


@dataclass
class _Run:
    """Everything one evaluation computed, before it is shaped into a result."""

    state: WorkingState
    log: EventLog
    schedule: list[Scheduled] = field(default_factory=list)
    outcomes: list[_Outcome] = field(default_factory=list)


@dataclass
class _Resource:
    location: str
    end: int | None = None
    end_key: str | None = None
    end_planned: int | None = None
    after_deadhead: bool = False
    last_driver: str | None = None


class DeterministicEngine:
    """EnginePort v1. Pure: no I/O, clock or randomness; never mutates its inputs."""

    def __init__(self, *, turnaround_after_deadhead: bool = False) -> None:
        self.turnaround_after_deadhead = turnaround_after_deadhead

    # ------------------------------------------------------------------ EnginePort

    def impact(self, world: World, incident: Incident) -> SimulationResult:
        plan = RecoveryPlan(
            id=NO_ACTION_PLAN_ID, source=PlanSource.NO_ACTION, actions=(NoAction(),)
        )
        return self.evaluate(world, incident, plan)

    def evaluate(self, world: World, incident: Incident, plan: RecoveryPlan) -> SimulationResult:
        run = self._run(world, incident, plan)
        return self._result(world, incident, plan, run)

    def _run(self, world, incident: Incident, plan: RecoveryPlan) -> _Run:
        """The scheduling core, shared by v1 worlds and v2 snapshots (app.engine.snapshot)."""
        self._check_incident(world, incident)
        state = apply_actions(world, incident, plan)
        state.violations += validate_static(world, state)
        log = EventLog()
        self._log_roots(world, incident, state, log)

        order, cycle = direct_schedule_order(state), None
        if order is None:  # a cycle: the NetworkX graph names it, exactly as before ENG-03
            graph = build_dependency_graph(world, state)
            cycle = find_cycle(graph)
            if not cycle:
                order = schedule_order(graph)
        if cycle:
            state.violate(
                ViolationCode.CYCLE_DETECTED,
                f"Dependency cycle: {' -> '.join(cycle)}.",
                tuple(cycle),
            )
            return _Run(state, log)

        schedule = self._schedule(world, incident, state, log, order)
        outcomes = self._outcomes(world, state, schedule, log)
        return _Run(state, log, schedule, outcomes)

    def options_for_leg(self, world: World, leg_id: str) -> list[VehicleOption]:
        leg = self._leg(world, leg_id)
        cargo = [world.shipment(s) for s in leg.shipment_ids]
        pallets = sum(s.pallets for s in cargo)
        cold = any(s.requires_reefer for s in cargo)
        links = {(t.origin, t.destination): t for t in world.travel}
        # Each vehicle's legs in planned order, grouped in one pass (ENG-03 profile: sorting
        # every leg once per candidate vehicle was O(V x L log L), 4 s per call at 2,500).
        committed_to: dict[str, list] = {}
        for lg in sorted(world.legs, key=lambda x: (x.planned_dep, x.id)):
            committed_to.setdefault(lg.vehicle_id, []).append(lg)
        options = []
        for v in sorted(world.vehicles, key=lambda v: v.id):
            if v.id == leg.vehicle_id:
                continue
            reasons = []
            if cold and v.type != VehicleType.REEFER:
                reasons.append("cold cargo needs a reefer")
            if pallets > v.capacity_pallets:
                reasons.append(f"{pallets} pallets > capacity {v.capacity_pallets}")
            minutes, km = 0, 0.0
            if v.location != leg.origin:
                link = links.get((v.location, leg.origin))
                if link is None:
                    reasons.append(f"no travel link {v.location} -> {leg.origin}")
                else:
                    minutes, km = link.travel_min, link.distance_km
            if not (
                v.available_from <= leg.planned_load_start and leg_end(leg) <= v.available_until
            ):
                reasons.append("outside availability window")
            eligible = not reasons
            committed = committed_to.get(v.id, ())
            reasons += [f"committed to {lg.id} at {hhmm(lg.planned_dep)}" for lg in committed]
            options.append(
                VehicleOption(
                    vehicle_id=v.id,
                    vehicle_type=v.type,
                    location=v.location,
                    capacity_pallets=v.capacity_pallets,
                    spare_pallets=max(0, v.capacity_pallets - pallets),
                    available_from=v.available_from,
                    reposition_min=minutes,
                    reposition_km=km,
                    eligible=eligible,
                    reasons=tuple(reasons),
                )
            )
        return sorted(options, key=lambda o: (not o.eligible, o.vehicle_id))

    def alternatives(self, world: World, shipment_id: str) -> list[LegOption]:
        if shipment_id not in {s.id for s in world.shipments}:
            raise UnknownEntityError("shipment", shipment_id)
        ship = world.shipment(shipment_id)
        route = [world.leg(i) for i in ship.leg_ids]
        pairs = {(lg.origin, lg.destination) for lg in route}
        vehicles = {v.id: v for v in world.vehicles}
        out = []
        for lg in world.legs:
            if lg.id in ship.leg_ids or lg.kind != LegKind.SERVICE:
                continue
            if (lg.origin, lg.destination) not in pairs:
                continue
            v = vehicles[lg.vehicle_id]
            used = sum(world.shipment(s).pallets for s in lg.shipment_ids)
            spare = max(0, v.capacity_pallets - used)
            reefer = v.type == VehicleType.REEFER
            reasons = []
            if ship.requires_reefer and not reefer:
                reasons.append("needs a reefer")
            if ship.pallets > spare:
                reasons.append(f"only {spare} spare pallets")
            out.append(
                LegOption(
                    leg_id=lg.id,
                    vehicle_id=lg.vehicle_id,
                    origin=lg.origin,
                    destination=lg.destination,
                    planned_dep=lg.planned_dep,
                    loading_cutoff=lg.planned_load_start,
                    spare_pallets=spare,
                    reefer=reefer,
                    eligible=not reasons,
                    reasons=tuple(reasons),
                )
            )
        return sorted(out, key=lambda o: (o.loading_cutoff, o.leg_id))

    # ------------------------------------------------------------------ internals

    @staticmethod
    def _leg(world: World, leg_id: str):
        if leg_id not in {lg.id for lg in world.legs}:
            raise UnknownEntityError("leg", leg_id)
        return world.leg(leg_id)

    @staticmethod
    def _check_incident(world, incident: Incident) -> None:
        if isinstance(incident, DriverUnavailableIncident):
            if incident.target_driver_id not in {d.id for d in world.drivers}:
                raise UnknownEntityError("driver", incident.target_driver_id)
        elif isinstance(incident, LegDelayIncident):
            if incident.target_leg_id not in {lg.id for lg in world.legs}:
                raise UnknownEntityError("leg", incident.target_leg_id)
            leg = world.leg(incident.target_leg_id)
            if leg.planned_dep + leg.travel_min <= incident.at:
                raise EngineInputError(
                    f"{leg.id} was planned to arrive before the delay was reported"
                )
        elif isinstance(incident, SiteDisruptionIncident):
            if incident.target_site_id not in {x.id for x in world.locations}:
                raise UnknownEntityError("site", incident.target_site_id)
        elif incident.target_vehicle_id not in {v.id for v in world.vehicles}:
            raise UnknownEntityError("vehicle", incident.target_vehicle_id)
        if not isinstance(world, SnapshotWorld):  # v1 World: one operating day
            if incident.at >= 1440 or incident.decision_time >= 1440:
                raise EngineInputError("incident must happen within the operating day (< 24:00)")
            return
        horizon = world.horizon_min
        if incident.at >= horizon or incident.decision_time >= horizon:
            raise EngineInputError(
                f"incident must happen within the snapshot horizon (< {horizon} min)"
            )

    @staticmethod
    def _log_roots(world: World, incident: Incident, state: WorkingState, log: EventLog) -> None:
        repair = incident.available_again_at
        if isinstance(incident, DriverUnavailableIncident):
            # No event type for a driver's return exists in the v1 contract: the return time is
            # a detail of the incident event, which is the cause of every leg it delays.
            log.add(
                "incident",
                incident.at,
                E.INCIDENT_APPLIED,
                incident.target_driver_id,
                incident_type=incident.type,
                unavailable_min=incident.unavailable_min,
                available_at=repair,
            )
        elif isinstance(incident, LegDelayIncident):
            log.add(
                "incident",
                incident.at,
                E.INCIDENT_APPLIED,
                incident.target_leg_id,
                incident_type=incident.type,
                delay_min=incident.delay_min,
            )
        elif isinstance(incident, SiteDisruptionIncident):
            log.add(
                "incident",
                incident.at,
                E.INCIDENT_APPLIED,
                incident.target_site_id,
                incident_type=incident.type,
                closed_min=incident.closed_min,
                available_at=repair,
            )
        else:
            log.add(
                "incident",
                incident.at,
                E.INCIDENT_APPLIED,
                incident.target_vehicle_id,
                repair_min=incident.repair_min,
                available_at=repair,
            )
        if repair is not None and isinstance(incident, VehicleBreakdownIncident):
            log.add("repaired", repair, E.VEHICLE_AVAILABLE, incident.target_vehicle_id, "incident")
        for a in state.applied:
            log.add(
                f"action-{a.index}",
                incident.decision_time,
                E.ACTION_APPLIED,
                a.entity_id,
                action_index=a.index,
                action=a.type,
                **a.detail,
            )

    def _schedule(
        self,
        world: World,
        incident: Incident,
        state: WorkingState,
        log: EventLog,
        order: list[str],
    ) -> list[Scheduled]:
        rules = world.rules
        vehicles = {v.id: v for v in world.vehicles}
        drivers = {d.id: d for d in world.drivers}
        links = {(t.origin, t.destination): t for t in world.travel}
        vstate = {v.id: _Resource(v.location) for v in world.vehicles}
        dstate = {d.id: _Resource(d.initial_location) for d in world.drivers}
        repair_end = incident.available_again_at
        broken, absent = broken_vehicle_id(incident), absent_driver_id(incident)
        delayed = incident.target_leg_id if isinstance(incident, LegDelayIncident) else None
        closed = incident.target_site_id if isinstance(incident, SiteDisruptionIncident) else None
        out: list[Scheduled] = []

        for leg_id in order:
            leg = state.legs[leg_id]
            v, d = vehicles[leg.vehicle_id], drivers[leg.driver_id]
            vs, ds = vstate[v.id], dstate[d.id]
            blame = leg.reassigned_by
            terms: list[tuple[int, str, str | None]] = [
                (v.available_from, "VEHICLE_AVAILABILITY", None),
                (d.shift_start, "DRIVER_SHIFT", None),
            ]
            if leg.hold_min:
                terms.append(
                    (leg.planned_load_start + leg.hold_min, "HOLD", f"action-{leg.hold_action}")
                )

            # Vehicle position: explicit DEADHEAD if it is elsewhere (nothing teleports).
            if vs.location != leg.origin:
                dh = self._deadhead(world, incident, state, log, leg, vs, dstate, links, blame)
                if dh is not None and dh.cancelled:  # its driver is gone: the leg cannot run
                    out.append(dh)
                    out.append(self._cancelled(leg, incident, log, "INCIDENT_DRIVER"))
                    continue
                if dh is not None:
                    out.append(dh)
            if vs.end is not None:
                gap = rules.vehicle_turnaround_min
                if vs.after_deadhead and not self.turnaround_after_deadhead:
                    gap = 0
                terms.append((vs.end + gap, "VEHICLE_SEQUENCE", vs.end_key))
            if ds.location != leg.origin:
                state.violate(
                    ViolationCode.LOCATION_MISMATCH,
                    f"Driver {d.id} is at {ds.location}, not at {leg.origin} for {leg.id}.",
                    (d.id, leg.id),
                    blame,
                )
            if ds.end is not None:
                terms.append((ds.end + rules.driver_gap_min, "DRIVER_SEQUENCE", ds.end_key))

            planned = leg.planned_load_start
            start = max([planned] + [t for t, _, _ in terms])
            # Pre-departure breakdown: the broken vehicle waits for the repair (or never runs).
            if v.id == broken and start + leg.load_min > incident.at:
                if repair_end is None:
                    out.append(self._cancelled(leg, incident, log, "INCIDENT_REPAIR"))
                    continue
                if start < repair_end:
                    terms.append((repair_end, "INCIDENT_REPAIR", "repaired"))
                    start = repair_end
            # Driver absence (ENG-04): same rule for the absent driver's legs.
            if d.id == absent and start + leg.load_min > incident.at:
                if repair_end is None:
                    out.append(self._cancelled(leg, incident, log, "INCIDENT_DRIVER"))
                    continue
                if start < repair_end:
                    terms.append((repair_end, "INCIDENT_DRIVER", "incident"))
                    start = repair_end
            # Site disruption (ENG-04): loading cannot start at a closed site.
            if leg.origin == closed and incident.at <= start < repair_end:
                terms.append((repair_end, "INCIDENT_SITE", "incident"))
                start = repair_end

            binding, cause = None, f"action-{blame}" if blame is not None else None
            if start > planned:
                best = [x for x in terms if x[0] == start]
                best.sort(key=lambda x: _BINDING_ORDER.index(x[1]))
                binding, cause = best[0][1], best[0][2]
            arrival = start + leg.load_min + leg.travel_min
            arrival_cause = f"dep-{leg.id}"
            if leg.id == delayed:  # en-route delay (ENG-04)
                arrival += incident.delay_min
                arrival_cause = "incident"
            unload_start, unload_cause = arrival, f"arr-{leg.id}"
            if leg.destination == closed and incident.at <= arrival < repair_end:
                unload_start, unload_cause = repair_end, "incident"  # waits for the reopening
            item = Scheduled(
                leg,
                start,
                start + leg.load_min,
                arrival,
                unload_start + leg.unload_min,
                binding,
                cause,
            )
            item.slack_consumed = self._slack(leg, vs, ds, rules)
            out.append(item)

            if item.unload_end > v.available_until:
                state.violate(
                    ViolationCode.VEHICLE_UNAVAILABLE,
                    f"{v.id} is needed until {hhmm(item.unload_end)}, available until "
                    f"{hhmm(v.available_until)}.",
                    (v.id, leg.id),
                    blame,
                )
            if item.unload_end > d.shift_end + d.max_overtime_min:
                state.violate(
                    ViolationCode.DRIVER_SHIFT_EXCEEDED,
                    f"{d.id} would work until {hhmm(item.unload_end)}; shift ends "
                    f"{hhmm(d.shift_end)}.",
                    (d.id, leg.id),
                    blame,
                )

            k = leg.id
            log.add(
                f"load-{k}",
                item.load_start,
                E.LEG_LOADING_STARTED,
                k,
                cause,
                planned=planned,
                binding=binding,
            )
            log.add(f"dep-{k}", item.dep, E.LEG_DEPARTED, k, f"load-{k}", planned=leg.planned_dep)
            log.add(f"arr-{k}", item.arrival, E.LEG_ARRIVED, k, arrival_cause)
            log.add(
                f"unl-{k}",
                item.unload_end,
                E.LEG_UNLOADED,
                k,
                unload_cause,
                planned=leg.planned_unload_end,
            )
            vs.location, vs.end, vs.end_key, vs.after_deadhead = (
                leg.destination,
                item.unload_end,
                f"unl-{k}",
                False,
            )
            vs.end_planned, vs.last_driver = leg.planned_unload_end, d.id
            ds.location, ds.end, ds.end_key = leg.destination, item.unload_end, f"unl-{k}"
            ds.end_planned = leg.planned_unload_end
        return out

    @staticmethod
    def _cancelled(leg: WorkingLeg, incident: Incident, log: EventLog, binding: str) -> Scheduled:
        t_cancel = max(incident.at, leg.planned_load_start)
        log.add(f"cancel-{leg.id}", t_cancel, E.LEG_CANCELLED, leg.id, "incident")
        return Scheduled(leg, None, None, None, None, binding, "incident", cancelled=True)

    def _deadhead(self, world, incident, state, log, leg, vs, dstate, links, blame):
        """Move the vehicle to `leg.origin`, driven by whoever brought it (FX-10)."""
        rules = world.rules
        link = links.get((vs.location, leg.origin))
        driver_id = vs.last_driver
        if driver_id is None and dstate[leg.driver_id].location == vs.location:
            driver_id = leg.driver_id  # vehicle never moved today: the leg's own driver fetches it
        if link is None or driver_id is None or dstate[driver_id].location != vs.location:
            state.violate(
                ViolationCode.LOCATION_MISMATCH,
                f"{leg.vehicle_id} is at {vs.location}, not at {leg.origin} for {leg.id}, and "
                "cannot be repositioned.",
                (leg.vehicle_id, leg.id),
                blame,
            )
            return None
        ds = dstate[driver_id]
        driver = next(d for d in world.drivers if d.id == driver_id)
        vehicle = next(v for v in world.vehicles if v.id == leg.vehicle_id)
        start = max(
            vehicle.available_from,
            driver.shift_start,
            (vs.end + rules.vehicle_turnaround_min) if vs.end is not None else 0,
            (ds.end + rules.driver_gap_min) if ds.end is not None else 0,
        )
        dh_id = f"DH-{leg.id}"[:48]
        cause = vs.end_key or (f"action-{blame}" if blame is not None else None)
        if driver_id == absent_driver_id(incident) and start > incident.at:
            back = incident.available_again_at
            if back is None:  # FX-10: nobody else may move it; the deadhead and its leg are off
                log.add(
                    f"cancel-{dh_id}", max(incident.at, start), E.LEG_CANCELLED, dh_id, "incident"
                )
                dh = self._deadhead_leg(dh_id, vs, leg, driver_id, start, link, blame)
                return Scheduled(
                    dh,
                    None,
                    None,
                    None,
                    None,
                    "INCIDENT_DRIVER",
                    "incident",
                    cancelled=True,
                    deadhead=True,
                )
            if start < back:
                start, cause = back, "incident"
        arrival = start + link.travel_min
        dh = self._deadhead_leg(dh_id, vs, leg, driver_id, start, link, blame)
        log.add(
            f"dh-{dh_id}",
            start,
            E.DEADHEAD_STARTED,
            dh_id,
            cause,
            origin=vs.location,
            destination=leg.origin,
            km=link.distance_km,
            driver=driver_id,
        )
        log.add(f"arr-{dh_id}", arrival, E.LEG_ARRIVED, dh_id, f"dh-{dh_id}")
        if arrival > driver.shift_end + driver.max_overtime_min:
            state.violate(
                ViolationCode.DRIVER_SHIFT_EXCEEDED,
                f"{driver_id} would deadhead until {hhmm(arrival)}; shift ends "
                f"{hhmm(driver.shift_end)}.",
                (driver_id, dh_id),
                blame,
            )
        state.action_cost += tariff_of(world).deadhead(link.distance_km)
        vs.location, vs.end, vs.end_key, vs.after_deadhead = (
            leg.origin,
            arrival,
            f"arr-{dh_id}",
            True,
        )
        vs.end_planned = None
        ds.location, ds.end, ds.end_key, ds.end_planned = leg.origin, arrival, f"arr-{dh_id}", None
        return Scheduled(dh, start, start, arrival, arrival, None, cause, deadhead=True)

    @staticmethod
    def _deadhead_leg(dh_id, vs, leg, driver_id, start, link, blame) -> WorkingLeg:
        return WorkingLeg(
            id=dh_id,
            kind=LegKind.DEADHEAD,
            origin=vs.location,
            destination=leg.origin,
            vehicle_id=leg.vehicle_id,
            driver_id=driver_id,
            planned_dep=start,
            load_min=0,
            travel_min=link.travel_min,
            unload_min=0,
            shipment_ids=[],
            reassigned_by=blame,
        )

    @staticmethod
    def _slack(leg: WorkingLeg, vs: _Resource, ds: _Resource, rules) -> int:
        """Planned buffer before this leg that an upstream delay used up."""
        used = 0
        for res, gap in ((vs, rules.vehicle_turnaround_min), (ds, rules.driver_gap_min)):
            if res.end is None or res.end_planned is None:
                continue
            upstream_delay = res.end - res.end_planned
            buffer = leg.planned_load_start - (res.end_planned + gap)
            if upstream_delay > 0 and buffer > 0:
                used = max(used, min(upstream_delay, buffer))
        return used

    @staticmethod
    def _outcomes(world, state, schedule, log) -> list[_Outcome]:
        rules, tariff = world.rules, tariff_of(world)
        by_leg = {s.leg.id: s for s in schedule}
        out = []
        for ship in sorted(world.shipments, key=lambda s: s.id):
            route = [by_leg.get(i) for i in state.routes[ship.id]]
            critical = ship.priority == Priority.CRITICAL
            missed_leg, cause, t_fail = None, None, None
            for n, step in enumerate(route):
                if step is None or step.cancelled:
                    leg_id = state.routes[ship.id][n]
                    cause = f"cancel-{leg_id}" if step else None
                    t_fail = log.raw[cause].t if cause in log.raw else None
                    break
                if n + 1 < len(route):
                    nxt = route[n + 1]
                    if nxt is None or nxt.cancelled:
                        continue
                    ready = step.unload_end + rules.transfer_processing_min
                    made = ready <= nxt.load_start
                    log.add(
                        f"ready-{ship.id}-{nxt.leg.id}",
                        ready,
                        E.TRANSFER_READY,
                        ship.id,
                        f"unl-{step.leg.id}",
                        to_leg=nxt.leg.id,
                        loading_cutoff=nxt.load_start,
                        made=made,
                        slack_min=nxt.load_start - ready,
                    )
                    if not made:
                        missed_leg = nxt.leg.id
                        cause = log.add(
                            f"missed-{ship.id}",
                            nxt.load_start,
                            E.CONNECTION_MISSED,
                            ship.id,
                            f"load-{step.leg.id}",
                            from_leg=step.leg.id,
                            to_leg=nxt.leg.id,
                            ready_at=ready,
                            loading_cutoff=nxt.load_start,
                        )
                        t_fail = nxt.load_start
                        break
            if (
                t_fail is not None
                or cause is not None
                or any(s is None or s.cancelled for s in route)
            ):
                fee = tariff.unfulfilled(critical)
                key = log.add(
                    f"unfulfilled-{ship.id}",
                    t_fail if t_fail is not None else 0,
                    E.SHIPMENT_UNFULFILLED,
                    ship.id,
                    cause,
                    deadline=ship.deadline,
                )
                out.append(
                    _Outcome(
                        {
                            "shipment_id": ship.id,
                            "priority": ship.priority,
                            "status": ShipmentStatus.UNFULFILLED,
                            "deadline": ship.deadline,
                            "delivered_at": None,
                            "missed_connection_leg_id": missed_leg,
                        },
                        fee,
                        key,
                    )
                )
                continue
            last = route[-1]
            late = max(0, last.unload_end - ship.deadline)
            if late == 0:
                status, fee = ShipmentStatus.DELIVERED_ON_TIME, tariff.zero()
            else:
                status = ShipmentStatus.DELIVERED_LATE
                fee = tariff.late(critical, late)
            key = log.add(
                f"delivered-{ship.id}",
                last.unload_end,
                E.SHIPMENT_DELIVERED,
                ship.id,
                f"unl-{last.leg.id}",
                deadline=ship.deadline,
                late_min=late,
            )
            out.append(
                _Outcome(
                    {
                        "shipment_id": ship.id,
                        "priority": ship.priority,
                        "status": status,
                        "deadline": ship.deadline,
                        "delivered_at": last.unload_end,
                        "late_min": late,
                    },
                    fee,
                    key,
                )
            )
        return out

    def _result(
        self,
        world,
        incident: Incident,
        plan: RecoveryPlan,
        run: _Run,
        *,
        identity: list | None = None,
        to_eur: Callable[[Amount], float] | None = None,
        memo: ResultMemo | None = None,
    ) -> SimulationResult:
        """Shape a run as the v1 SimulationResult. `identity` names the input in the scenario
        id and state hash (v1: world id + version). `to_eur` converts the tariff's amounts to
        euros for display (v1: the amounts already are euros). `memo` shares identical events,
        timings and outcomes with earlier results of the same input (app.engine.memo); the
        result is the same with or without it."""
        state, log, schedule = run.state, run.log, run.schedule
        identity = identity if identity is not None else [world.world_id, world.version]
        eur = to_eur or (lambda amount: amount)
        by_leg_id = sorted(schedule, key=lambda s: s.leg.id)
        timing_fields = [
            {
                "leg_id": s.leg.id,
                "vehicle_id": s.leg.vehicle_id,
                "driver_id": s.leg.driver_id,
                "planned_load_start": s.leg.planned_load_start,
                "planned_dep": s.leg.planned_dep,
                "planned_unload_end": s.leg.planned_unload_end,
                "load_start": s.load_start,
                "dep": s.dep,
                "arrival": s.arrival,
                "unload_end": s.unload_end,
                "delay_min": s.delay,
                "status": LegStatus.CANCELLED
                if s.cancelled
                else LegStatus.DELAYED
                if s.delay > 0
                else LegStatus.ON_TIME,
                "binding_constraint": s.binding,
                "cause_event_id": None,  # set below, once evidence ids exist
                "slack_consumed_min": s.slack_consumed,
            }
            for s in by_leg_id
        ]
        cause_keys = [s.cause_key for s in by_leg_id]
        if memo is None:
            events = log.finalize()
            for f, k in zip(timing_fields, cause_keys, strict=True):
                f["cause_event_id"] = log.id_of(k)
            timings = tuple(LegTiming(**f) for f in timing_fields)
            outcomes = tuple(
                ShipmentOutcome(**o.fields, penalty_eur=eur(o.penalty), cause_event_id=o.cause_key)
                for o in run.outcomes
            )
            outcomes = tuple(
                o.model_copy(update={"cause_event_id": log.id_of(o.cause_event_id)})
                for o in outcomes
            )
            texts = None
        else:
            events, event_texts = log.finalize_shared(memo)
            for f, k in zip(timing_fields, cause_keys, strict=True):
                f["cause_event_id"] = log.id_of(k)
            timings, timing_texts = _shared_timings(memo, timing_fields)
            outcomes, outcome_texts = _shared_outcomes(memo, run, eur, log)
            texts = (event_texts, timing_texts, outcome_texts)
        violations = tuple(_unique(state.violations))
        penalty = sum(o.penalty_eur for o in outcomes)
        action_cost = eur(tariff_of(world).settle(state.action_cost))
        count = {s: sum(o.status == s for o in outcomes) for s in ShipmentStatus}
        metrics = ScenarioMetrics(
            objective_eur=round(action_cost + penalty, 2),
            action_cost_eur=action_cost,
            penalty_eur=round(penalty, 2),
            on_time=count[ShipmentStatus.DELIVERED_ON_TIME],
            late=count[ShipmentStatus.DELIVERED_LATE],
            unfulfilled=count[ShipmentStatus.UNFULFILLED],
            critical_breaches=sum(
                o.priority == Priority.CRITICAL and o.status != ShipmentStatus.DELIVERED_ON_TIME
                for o in outcomes
            ),
            hard_violations=len(violations),
        )

        targets = []
        for o in outcomes:
            if o.cause_event_id:
                text = (
                    f"{o.shipment_id} unfulfilled"
                    + (
                        f" (missed {o.missed_connection_leg_id})"
                        if o.missed_connection_leg_id
                        else ""
                    )
                    if o.status == ShipmentStatus.UNFULFILLED
                    else f"{o.shipment_id} delivered {hhmm(o.delivered_at)}"
                    f" ({'late ' + str(o.late_min) + ' min' if o.late_min else 'on time'},"
                    f" deadline {hhmm(o.deadline)})"
                )
                targets.append((o.shipment_id, o.cause_event_id, text))
        for t in timings:
            if t.status != LegStatus.ON_TIME:
                ev = next(
                    (
                        e.id
                        for e in events
                        if e.entity_id == t.leg_id
                        and e.type in (E.LEG_LOADING_STARTED, E.LEG_CANCELLED)
                    ),
                    None,
                )
                if ev:
                    text = (
                        f"{t.leg_id} cancelled"
                        if t.status == LegStatus.CANCELLED
                        else f"{t.leg_id} departs {hhmm(t.dep)} (+{t.delay_min} min, "
                        f"{t.binding_constraint})"
                    )
                    targets.append((t.leg_id, ev, text))
        paths = causal_paths(events, targets)
        evidence = sorted(
            {i for p in paths for i in p.event_ids}
            | {o.cause_event_id for o in outcomes if o.cause_event_id},
            key=lambda x: int(x.split("-")[1]),
        )

        head = {
            "world": identity,
            "incident": incident.model_dump(mode="json", exclude={"source_text"}),
            "plan": plan.model_dump(mode="json"),
            "engine": {"turnaround_after_deadhead": self.turnaround_after_deadhead},
            "violations": [v.model_dump(mode="json") for v in violations],
            "metrics": metrics.model_dump(mode="json"),
        }
        if texts is None:
            canonical = json_text(
                {
                    **head,
                    "timings": [t.model_dump(mode="json") for t in timings],
                    "outcomes": [o.model_dump(mode="json") for o in outcomes],
                    "events": [e.model_dump(mode="json") for e in events],
                }
            )
        else:  # the same text, assembled from the memo's per-item texts
            canonical = canonical_text(
                {
                    **{k: json_text(v) for k, v in head.items()},
                    "timings": array_text(texts[1]),
                    "outcomes": array_text(texts[2]),
                    "events": array_text(texts[0]),
                }
            )
        digest = hashlib.sha256(canonical.encode()).hexdigest()
        scenario_key = json.dumps(
            [
                *identity,
                incident.model_dump(mode="json", exclude={"source_text"}),
                plan.model_dump(mode="json"),
                self.turnaround_after_deadhead,
            ],
            sort_keys=True,
        )
        return SimulationResult(
            scenario_id="sc-" + hashlib.sha256(scenario_key.encode()).hexdigest()[:12],
            plan_id=plan.id,
            source=plan.source,
            origin=ResultOrigin.ENGINE,
            world_id=world.world_id,
            world_version=world.version,
            feasible=not violations,
            violations=violations,
            leg_timings=timings,
            shipment_outcomes=outcomes,
            events=events,
            causal_paths=paths,
            metrics=metrics,
            evidence_ids=tuple(evidence),
            state_hash=digest,
        )


def _shared_timings(memo: ResultMemo, rows: list[dict]) -> tuple[tuple, list[str]]:
    table = memo.timings
    found = table.items.get
    built = []
    for f in rows:
        key = items_key(f)
        built.append(found(key) or table.put(key, LegTiming(**f)))
    return tuple(m for m, _ in built), [t for _, t in built]


def _shared_outcomes(memo: ResultMemo, run: _Run, eur, log: EventLog) -> tuple[tuple, list[str]]:
    """The plain path's two steps (validate with the internal cause key, then copy with the
    evidence id), done once per distinct outcome."""
    table = memo.outcomes
    found = table.items.get
    built = []
    for o in run.outcomes:
        penalty = eur(o.penalty)
        final = log.id_of(o.cause_key)
        key = (items_key(o.fields), atom(penalty), atom(o.cause_key), atom(final))
        hit = found(key)
        if hit is None:
            first = ShipmentOutcome(**o.fields, penalty_eur=penalty, cause_event_id=o.cause_key)
            hit = table.put(key, first.model_copy(update={"cause_event_id": final}))
        built.append(hit)
    return tuple(m for m, _ in built), [t for _, t in built]


def leg_end(leg) -> int:
    return leg.planned_dep + leg.travel_min + leg.unload_min


def _unique(violations: list[ConstraintViolation]) -> list[ConstraintViolation]:
    seen, out = set(), []
    for v in violations:
        key = (v.code, v.entity_ids, v.action_index)
        if key not in seen:
            seen.add(key)
            out.append(v)
    return out
