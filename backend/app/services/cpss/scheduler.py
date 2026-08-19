"""Scheduling runs over an operator profile's fleet.

Wraps the runtime and the environment into a stepping session that produces
frames for streaming and cumulative, per-satellite metrics for reporting. The
metric definitions follow the published evaluation protocol so numbers shown
for a real fleet are directly comparable with the benchmark tables.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any, Iterator

import numpy as np

from ..profiles import Profile
from ...ingest.tle import TLEStore
from .environment import FleetMember, FleetSchedulingEnvironment, GroundStation
from .runtime import CpssRuntime


@dataclass
class SatelliteTally:
    """Cumulative counters for one satellite across a run."""

    norad_id: int
    name: str
    role: str
    instrument: str
    steps: int = 0
    sense_count: int = 0
    transmissions: int = 0
    tx_attempts: int = 0
    blocked_transmissions: int = 0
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
    gate_sums: dict[str, float] = field(
        default_factory=lambda: {"semantic": 0.0, "channel": 0.0, "coordination": 0.0}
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
            "transmissions": self.transmissions,
            "tx_attempts": self.tx_attempts,
            "blocked_transmissions": self.blocked_transmissions,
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
            "mean_gates": {
                key: round(value / steps, 4) for key, value in self.gate_sums.items()
            },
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

        station = GroundStation(
            name=profile.station_name,
            latitude_deg=profile.station_lat,
            longitude_deg=profile.station_lon,
            elevation_m=profile.station_elevation_m,
        )
        self.environment: FleetSchedulingEnvironment = runtime.build_environment(
            members, station, start_time=start_time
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
        gate_records, messages = self.runtime.decide(self.environment)

        sense_flags = [record["sense"] for record in gate_records]
        transmit_flags = [record["transmit"] for record in gate_records]

        # Snapshot geometry before stepping so the frame matches the decision.
        satellites = []
        for index, (state, gates) in enumerate(zip(states, gate_records)):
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
                    "visible": state.visible,
                    "eclipse": bool(state.eclipse >= 0.5),
                    "battery_wh": round(state.battery_wh, 3),
                    "alive": state.alive,
                    "tile_class": state.tile_class,
                    "tile_voi": state.tile_voi,
                    "is_priority": is_priority,
                    "gates": {
                        "semantic": round(gates["p_semantic"], 5),
                        "channel": round(gates["p_channel"], 5),
                        "coordination": round(gates["p_coordination"], 5),
                        "product": round(gates["p_transmit"], 7),
                    },
                    "is_leader": gates["is_leader"],
                    "sense": gates["sense"],
                    "transmit_intent": gates["transmit"],
                }
            )

        outcomes = self.environment.step(sense_flags, transmit_flags, messages)

        for index, (tally, outcome, entry) in enumerate(zip(self.tallies, outcomes, satellites)):
            tally.steps += 1
            tally.sense_count += int(outcome["sensing"])
            tally.visible_steps += int(outcome["visible"])
            tally.bus_energy_wh += outcome["bus_energy_wh"]
            tally.imager_energy_wh += outcome["imager_energy_wh"]
            tally.tx_energy_wh += outcome["tx_energy_wh"]
            tally.total_voi += outcome["delivered_voi"]
            tally.alive = outcome["alive"]
            if outcome["transmit_requested"]:
                tally.tx_attempts += 1
            if outcome["transmitting"]:
                tally.transmissions += 1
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
            tally.gate_sums["semantic"] += entry["gates"]["semantic"]
            tally.gate_sums["channel"] += entry["gates"]["channel"]
            tally.gate_sums["coordination"] += entry["gates"]["coordination"]

            entry["transmitting"] = outcome["transmitting"]
            entry["delivered_voi"] = outcome["delivered_voi"]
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
        captured = sum(tally.priority_captured for tally in self.tallies)
        opportunities = sum(tally.priority_opportunities for tally in self.tallies)
        batteries = [tally.battery_wh for tally in self.tallies] or [0.0]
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
            "tx_attempts": sum(tally.tx_attempts for tally in self.tallies),
            "transmissions": transmissions,
            "priority_captured": captured,
            "priority_opportunities": opportunities,
            "priority_capture_rate": round(100.0 * captured / opportunities, 2)
            if opportunities
            else 0.0,
            "mean_battery_wh": round(float(np.mean(batteries)), 3),
            "min_battery_wh": round(float(np.min(batteries)), 3),
            "alive": sum(1 for tally in self.tallies if tally.alive),
            "fleet_size": len(self.tallies),
        }

    def report(self) -> dict[str, Any]:
        return {
            "profile": self.profile.as_dict(),
            "started_at": self.started_at.isoformat(),
            "step_seconds": self.environment.step_seconds,
            "isl_range_km": self.environment.isl_range_km,
            "elevation_threshold_deg": self.environment.elevation_threshold_deg,
            "priority_threshold_voi": self.priority_threshold,
            "totals": self.totals(),
            "satellites": [tally.as_dict() for tally in self.tallies],
        }
