"""Scheduling runs over an operator profile's fleet.

Wraps the runtime and the environment into a stepping session that produces
frames for streaming and cumulative, per-satellite metrics for reporting. The
metric definitions follow the published evaluation protocol so numbers shown
for a real fleet are directly comparable with the benchmark tables.

Gate activity is reported as a distribution, not only as a mean. The defect
that motivated the corrected checkpoint was two gates sitting at a constant:
their means looked unremarkable while their standard deviation was under
0.001 and no counterfactual flip existed anywhere in a run. A mean cannot show
that, so every run also carries each gate's spread and how often it crossed
its own decision boundary.
"""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any, Iterator

import numpy as np

from ..profiles import Profile
from ...ingest.tle import TLEStore
from .environment import FleetMember, FleetSchedulingEnvironment, GroundStation
from .runtime import CpssRuntime

GATE_KEYS = ("semantic", "channel", "coordination")


class GateTrace:
    """Running distribution of one gate's value across a run.

    Kept as streaming moments rather than a retained sample so a 4000-step run
    over a large fleet costs a few floats instead of a few hundred thousand.
    """

    __slots__ = ("count", "total", "total_sq", "minimum", "maximum", "open_steps")

    def __init__(self) -> None:
        self.count = 0
        self.total = 0.0
        self.total_sq = 0.0
        self.minimum = float("inf")
        self.maximum = float("-inf")
        self.open_steps = 0

    def observe(self, value: float) -> None:
        self.count += 1
        self.total += value
        self.total_sq += value * value
        self.minimum = min(self.minimum, value)
        self.maximum = max(self.maximum, value)
        if value > 0.5:
            self.open_steps += 1

    @property
    def mean(self) -> float:
        return self.total / self.count if self.count else 0.0

    @property
    def std(self) -> float:
        if self.count < 2:
            return 0.0
        variance = self.total_sq / self.count - self.mean**2
        return float(np.sqrt(max(0.0, variance)))

    def as_dict(self) -> dict[str, Any]:
        return {
            "mean": round(self.mean, 5),
            "std": round(self.std, 5),
            "min": round(self.minimum, 5) if self.count else 0.0,
            "max": round(self.maximum, 5) if self.count else 0.0,
            "open_rate": round(100.0 * self.open_steps / self.count, 2) if self.count else 0.0,
            # A gate whose value never moves is not a decision factor, whatever
            # its mean. This is the check the corrected checkpoint exists for.
            "active": bool(self.count > 1 and self.std > 1e-3),
        }


@dataclass
class SatelliteTally:
    """Cumulative counters for one satellite across a run."""

    norad_id: int
    name: str
    role: str
    instrument: str
    steps: int = 0
    sense_count: int = 0
    acquisitions: int = 0
    transmissions: int = 0
    tx_attempts: int = 0
    blocked_transmissions: int = 0
    empty_transmissions: int = 0
    decode_failures: int = 0
    duplicates: int = 0
    requests_served: int = 0
    visible_steps: int = 0
    total_voi: float = 0.0
    bus_energy_wh: float = 0.0
    tx_energy_wh: float = 0.0
    imager_energy_wh: float = 0.0
    priority_captured: int = 0
    priority_opportunities: int = 0
    battery_wh: float = 0.0
    min_battery_wh: float = float("inf")
    battery_sum: float = 0.0
    alive: bool = True
    contacts_by_station: Counter = field(default_factory=Counter)
    gates: dict[str, GateTrace] = field(
        default_factory=lambda: {key: GateTrace() for key in GATE_KEYS}
    )

    def as_dict(self) -> dict[str, Any]:
        steps = max(1, self.steps)
        return {
            "norad_id": self.norad_id,
            "name": self.name,
            "role": self.role,
            "instrument": self.instrument,
            "steps": self.steps,
            "sense_count": self.sense_count,
            "acquisitions": self.acquisitions,
            "transmissions": self.transmissions,
            "tx_attempts": self.tx_attempts,
            "blocked_transmissions": self.blocked_transmissions,
            "empty_transmissions": self.empty_transmissions,
            "decode_failures": self.decode_failures,
            "decode_rate": round(self.decode_rate, 2),
            "duplicates": self.duplicates,
            "requests_served": self.requests_served,
            "visible_steps": self.visible_steps,
            "total_voi": round(self.total_voi, 3),
            "bus_energy_wh": round(self.bus_energy_wh, 4),
            "tx_energy_wh": round(self.tx_energy_wh, 4),
            "imager_energy_wh": round(self.imager_energy_wh, 4),
            "active_energy_wh": round(self.active_energy_wh, 4),
            "voi_per_joule": round(self.voi_per_joule, 3),
            "voi_per_joule_tx_only": round(self.voi_per_joule_tx_only, 3),
            "priority_captured": self.priority_captured,
            "priority_opportunities": self.priority_opportunities,
            "priority_capture_rate": round(self.priority_capture_rate, 2),
            "battery_wh": round(self.battery_wh, 3),
            "mean_battery_wh": round(self.battery_sum / steps, 3),
            "min_battery_wh": round(
                self.min_battery_wh if self.min_battery_wh != float("inf") else 0.0, 3
            ),
            "alive": self.alive,
            "contacts_by_station": dict(self.contacts_by_station),
            "mean_gates": {key: round(trace.mean, 4) for key, trace in self.gates.items()},
            "gate_activity": {key: trace.as_dict() for key, trace in self.gates.items()},
        }

    @property
    def active_energy_wh(self) -> float:
        """Marginal energy the scheduler is responsible for.

        The published efficiency metric charges a policy for the imager it
        switches on and the transmitter it keys, not for the always-on bus,
        so that always-sense baselines are costed honestly.
        """
        return self.tx_energy_wh + self.imager_energy_wh

    @property
    def voi_per_joule(self) -> float:
        active = self.active_energy_wh
        return self.total_voi / active if active > 0 else 0.0

    @property
    def voi_per_joule_tx_only(self) -> float:
        return self.total_voi / self.tx_energy_wh if self.tx_energy_wh > 0 else 0.0

    @property
    def decode_rate(self) -> float:
        """Share of keyed frames that survived the channel."""
        frames = self.transmissions + self.decode_failures
        return 100.0 * self.transmissions / frames if frames else 0.0

    @property
    def priority_capture_rate(self) -> float:
        if self.priority_opportunities <= 0:
            return 0.0
        return 100.0 * self.priority_captured / self.priority_opportunities


class SchedulingRun:
    """A stepping CPSS session bound to one profile's fleet."""

    def __init__(
        self,
        runtime: CpssRuntime,
        profile: Profile,
        tle_store: TLEStore,
        *,
        max_steps: int,
        start_time: datetime | None = None,
    ) -> None:
        self.runtime = runtime
        self.profile = profile
        self.max_steps = int(max_steps)

        members = self._resolve_members(profile, tle_store)
        if not members:
            raise ValueError(
                f"No orbital elements are available for the satellites on profile '{profile.id}'"
            )

        stations = [
            GroundStation(
                name=entry.name,
                latitude_deg=entry.latitude_deg,
                longitude_deg=entry.longitude_deg,
                elevation_m=entry.elevation_m,
            )
            for entry in profile.ground_segment()
        ]
        self.environment: FleetSchedulingEnvironment = runtime.build_environment(
            members, stations, start_time=start_time
        )
        # A tile counts as a priority opportunity when its value-of-information
        # weight reaches the top of the mission's configured scale.
        self.priority_threshold = runtime._grid.voi_scale if runtime._grid else 0.0
        self.tallies = [
            SatelliteTally(
                norad_id=member.norad_id,
                name=member.name,
                role=member.role,
                instrument=member.instrument,
                battery_wh=self.environment.power.battery_max_wh,
            )
            for member in members
        ]
        self.fleet_gates = {key: GateTrace() for key in GATE_KEYS}
        self.contention_groups = 0
        self.connected_contention_groups = 0
        self.started_at = datetime.now(timezone.utc)

    @staticmethod
    def _resolve_members(profile: Profile, tle_store: TLEStore) -> list[FleetMember]:
        members: list[FleetMember] = []
        for entry in profile.satellites:
            try:
                satellite = tle_store.get(entry.name)
            except KeyError:
                continue
            members.append(
                FleetMember(
                    norad_id=entry.norad_id,
                    name=entry.name,
                    role=entry.role,
                    instrument=entry.instrument,
                    satellite=satellite,
                )
            )
        return members

    # ── stepping ─────────────────────────────────────────────────────────
    def step(self) -> dict[str, Any]:
        """Advance one decision round and return a streamable frame."""
        moment = self.environment.moment
        states = self.environment.states
        gate_records = self.runtime.decide(self.environment)

        # Recorded before the step, because contention is a property of what
        # the fleet is holding when it decides, not of what it did afterwards.
        groups = self.environment.contention_groups()
        self.contention_groups += len(groups)
        self.connected_contention_groups += sum(1 for group in groups if group["isl_connected"])

        sense_flags = [record["sense"] for record in gate_records]
        transmit_flags = [record["transmit"] for record in gate_records]

        # Snapshot geometry before stepping so the frame matches the decision.
        satellites = []
        for state, gates in zip(states, gate_records):
            is_priority = state.tile_voi >= self.priority_threshold > 0.0
            satellites.append(
                {
                    "norad_id": state.norad_id,
                    "name": state.name,
                    "role": state.role,
                    "instrument": state.instrument,
                    "lat": round(state.latitude_deg, 4),
                    "lon": round(state.longitude_deg, 4),
                    "altitude_km": round(state.altitude_km, 2),
                    "elevation_deg": round(state.elevation_deg, 2),
                    "station": state.station_name,
                    "station_index": state.station_index,
                    "visible": state.visible,
                    "eclipse": bool(state.eclipse >= 0.5),
                    "battery_wh": round(state.battery_wh, 3),
                    "alive": state.alive,
                    "tile_class": state.tile_class,
                    "tile_voi": state.tile_voi,
                    "is_priority": is_priority,
                    "decode_probability": round(state.decode_probability, 5),
                    "buffered": state.buffered,
                    "held_request_id": state.held_request_id,
                    "held_priority": round(state.held_priority, 2),
                    "held_age_steps": state.held_age_steps,
                    "gates": {
                        "semantic": round(gates["p_semantic"], 5),
                        "channel": round(gates["p_channel"], 5),
                        "coordination": round(gates["p_coordination"], 5),
                        "product": round(gates["p_transmit"], 7),
                    },
                    "predicted_best_snr": round(gates["predicted_best_snr"], 5),
                    "is_leader": gates["is_leader"],
                    "sense": gates["sense"],
                    "transmit_intent": gates["transmit"],
                }
            )

        outcomes = self.environment.step(sense_flags, transmit_flags)

        for index, (tally, outcome, entry) in enumerate(zip(self.tallies, outcomes, satellites)):
            tally.steps += 1
            tally.sense_count += int(outcome["sensing"])
            tally.acquisitions += int(outcome["acquired"])
            tally.visible_steps += int(outcome["visible"])
            tally.bus_energy_wh += outcome["bus_energy_wh"]
            tally.imager_energy_wh += outcome["imager_energy_wh"]
            tally.tx_energy_wh += outcome["tx_energy_wh"]
            tally.total_voi += outcome["delivered_voi"]
            tally.alive = outcome["alive"]
            if outcome["transmit_requested"]:
                tally.tx_attempts += 1
            if outcome["transmitting"]:
                tally.contacts_by_station[outcome["station"]] += 1
                if outcome["empty_buffer"]:
                    tally.empty_transmissions += 1
                elif outcome["decoded"]:
                    tally.transmissions += 1
                    tally.duplicates += int(outcome["duplicate"])
                    tally.requests_served += int(outcome["request_served"] is not None)
                else:
                    tally.decode_failures += 1
            elif outcome["transmit_requested"]:
                tally.blocked_transmissions += 1
            if entry["is_priority"] and outcome["visible"]:
                tally.priority_opportunities += 1
                if outcome["transmitting"]:
                    tally.priority_captured += 1
            battery = self.environment.states[index].battery_wh
            tally.battery_wh = battery
            tally.battery_sum += battery
            tally.min_battery_wh = min(tally.min_battery_wh, battery)
            for key in GATE_KEYS:
                value = entry["gates"][key]
                tally.gates[key].observe(value)
                self.fleet_gates[key].observe(value)

            entry["transmitting"] = outcome["transmitting"]
            entry["decoded"] = outcome["decoded"]
            entry["delivered_voi"] = outcome["delivered_voi"]
            entry["request_served"] = outcome["request_served"]
            # Running totals travel with every frame so the fleet view is
            # useful during a run, not only once the final report lands.
            entry["cumulative"] = {
                "transmissions": tally.transmissions,
                "sense_count": tally.sense_count,
                "total_voi": round(tally.total_voi, 2),
                "voi_per_joule": round(tally.voi_per_joule, 2),
                "priority_capture_rate": round(tally.priority_capture_rate, 1),
                "priority_captured": tally.priority_captured,
                "priority_opportunities": tally.priority_opportunities,
            }

        links = [
            {"source": first, "target": second, "range_km": round(separation, 1)}
            for first, second, separation in self.environment.links()
        ]

        return {
            "step": self.environment.step_index,
            "timestamp": moment.isoformat(),
            "satellites": satellites,
            "links": links,
            "contention": {
                "groups": len(groups),
                "isl_connected": sum(1 for group in groups if group["isl_connected"]),
                "detail": groups[:8],
            },
            "demand": self.environment.demand_summary(),
            "totals": self.totals(),
        }

    def frames(self) -> Iterator[dict[str, Any]]:
        while self.environment.step_index < self.max_steps:
            yield self.step()

    # ── reporting ────────────────────────────────────────────────────────
    def totals(self) -> dict[str, Any]:
        total_voi = sum(tally.total_voi for tally in self.tallies)
        bus_energy = sum(tally.bus_energy_wh for tally in self.tallies)
        tx_energy = sum(tally.tx_energy_wh for tally in self.tallies)
        imager_energy = sum(tally.imager_energy_wh for tally in self.tallies)
        active_energy = tx_energy + imager_energy
        transmissions = sum(tally.transmissions for tally in self.tallies)
        decode_failures = sum(tally.decode_failures for tally in self.tallies)
        captured = sum(tally.priority_captured for tally in self.tallies)
        opportunities = sum(tally.priority_opportunities for tally in self.tallies)
        batteries = [tally.battery_wh for tally in self.tallies] or [0.0]
        frames = transmissions + decode_failures
        contacts: Counter = Counter()
        for tally in self.tallies:
            contacts.update(tally.contacts_by_station)
        return {
            "steps": self.environment.step_index,
            "total_voi": round(total_voi, 2),
            "bus_energy_wh": round(bus_energy, 4),
            "tx_energy_wh": round(tx_energy, 4),
            "imager_energy_wh": round(imager_energy, 4),
            "active_energy_wh": round(active_energy, 4),
            "voi_per_joule": round(total_voi / active_energy, 3) if active_energy > 0 else 0.0,
            "voi_per_joule_tx_only": round(total_voi / tx_energy, 3) if tx_energy > 0 else 0.0,
            "sense_count": sum(tally.sense_count for tally in self.tallies),
            "acquisitions": sum(tally.acquisitions for tally in self.tallies),
            "tx_attempts": sum(tally.tx_attempts for tally in self.tallies),
            "transmissions": transmissions,
            "decode_failures": decode_failures,
            "decode_rate": round(100.0 * transmissions / frames, 2) if frames else 0.0,
            "empty_transmissions": sum(tally.empty_transmissions for tally in self.tallies),
            "duplicates": sum(tally.duplicates for tally in self.tallies),
            "requests_served": sum(tally.requests_served for tally in self.tallies),
            "priority_captured": captured,
            "priority_opportunities": opportunities,
            "priority_capture_rate": round(100.0 * captured / opportunities, 2)
            if opportunities
            else 0.0,
            "mean_battery_wh": round(float(np.mean(batteries)), 3),
            "min_battery_wh": round(float(np.min(batteries)), 3),
            "alive": sum(1 for tally in self.tallies if tally.alive),
            "fleet_size": len(self.tallies),
            "contacts_by_station": dict(contacts),
            "contention_groups": self.contention_groups,
            "contention_groups_isl_connected": self.connected_contention_groups,
            "gate_activity": {key: trace.as_dict() for key, trace in self.fleet_gates.items()},
        }

    def report(self) -> dict[str, Any]:
        return {
            "profile": self.profile.as_dict(),
            "started_at": self.started_at.isoformat(),
            "step_seconds": self.environment.step_seconds,
            "isl_range_km": self.environment.isl_range_km,
            "elevation_threshold_deg": self.environment.elevation_threshold_deg,
            "priority_threshold_voi": self.priority_threshold,
            "environment": self.environment.describe(),
            "demand": self.environment.demand_summary(),
            "stations": [
                {
                    "name": station.name,
                    "lat": station.latitude_deg,
                    "lon": station.longitude_deg,
                    "elevation_m": station.elevation_m,
                }
                for station in self.environment.stations
            ],
            "totals": self.totals(),
            "satellites": [tally.as_dict() for tally in self.tallies],
        }
