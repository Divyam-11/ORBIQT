"""A CPSS scheduling environment driven by real satellite elements.

The published CPSS results come from a Walker-Delta constellation propagated
with a Cowell+J2 integrator. This module keeps the *observation contract* the
trained policy expects while sourcing the orbital state from the real elements
of the satellites attached to an operator profile, propagated with the same
SGP4/skyfield stack the rest of the service already uses.

The observation contract, reproduced exactly:

    image      float32[3, 64, 64]  EuroSAT tile for the current orbital bin
    telemetry  float32[5]          [battery/B_max, eclipse, (elev+90)/180,
                                    x/7000, y/7000]
    neighbours float32[K, 5]       ISL messages broadcast by in-range peers

Power accounting, eclipse geometry, the ground-station elevation gate, and the
orbital-angle to tile mapping all follow the simulator the policy was trained
against, so gate probabilities remain interpretable against the paper.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Sequence

import numpy as np
from skyfield.api import EarthSatellite, load, wgs84

# Radius used by the cylindrical shadow test, in kilometres.
EARTH_RADIUS_KM = 6378.137
# Position normalisation divisor used by the trained observation encoder.
POSITION_NORMALISER_KM = 7000.0
# Width of an ISL message, in floats.
ISL_MESSAGE_DIM = 5


def _solar_direction(moment: datetime) -> np.ndarray:
    """Unit vector toward the Sun in the equatorial frame.

    Uses the low-precision almanac series, which is accurate to well under a
    degree. The value is only consumed by a cylindrical shadow test, so this
    avoids requiring a planetary ephemeris download at serving time.
    """
    utc = moment.astimezone(timezone.utc)
    julian = (
        367 * utc.year
        - (7 * (utc.year + (utc.month + 9) // 12)) // 4
        + (275 * utc.month) // 9
        + utc.day
        + 1721013.5
        + (utc.hour + utc.minute / 60.0 + utc.second / 3600.0) / 24.0
    )
    days = julian - 2451545.0
    mean_longitude = math.radians((280.460 + 0.9856474 * days) % 360.0)
    mean_anomaly = math.radians((357.528 + 0.9856003 * days) % 360.0)
    ecliptic_longitude = mean_longitude + math.radians(
        1.915 * math.sin(mean_anomaly) + 0.020 * math.sin(2.0 * mean_anomaly)
    )
    obliquity = math.radians(23.439 - 0.0000004 * days)
    vector = np.array(
        [
            math.cos(ecliptic_longitude),
            math.cos(obliquity) * math.sin(ecliptic_longitude),
            math.sin(obliquity) * math.sin(ecliptic_longitude),
        ],
        dtype=np.float64,
    )
    return vector / np.linalg.norm(vector)


@dataclass
class GroundStation:
    name: str
    latitude_deg: float
    longitude_deg: float
    elevation_m: float


@dataclass
class FleetMember:
    """One real satellite participating in a scheduling run."""

    norad_id: int
    name: str
    role: str
    instrument: str
    satellite: EarthSatellite


@dataclass
class PowerModel:
    battery_max_wh: float
    bus_w: float
    sensor_w: float
    imager_w: float
    transmit_w: float
    solar_w: float
    kill_wh: float


@dataclass
class SatelliteState:
    """Per-step physical and decision state for one satellite."""

    norad_id: int
    name: str
    role: str
    instrument: str
    latitude_deg: float = 0.0
    longitude_deg: float = 0.0
    altitude_km: float = 0.0
    position_km: np.ndarray = field(default_factory=lambda: np.zeros(3))
    elevation_deg: float = -90.0
    eclipse: float = 0.0
    battery_wh: float = 0.0
    visible: bool = False
    alive: bool = True
    orbital_angle_deg: float = 0.0
    tile_class: str = ""
    tile_voi: float = 0.0


class TileGrid:
    """Orbital-angle to EuroSAT tile mapping, loaded from the distilled pack."""

    def __init__(self, pack_path: str | Path) -> None:
        path = Path(pack_path)
        if not path.is_file():
            raise FileNotFoundError(f"EuroSAT bin pack not found at {path}")
        with np.load(path, allow_pickle=True) as payload:
            self._tiles = payload["tiles"].astype(np.float32) / 255.0
            self._classes = [str(value) for value in payload["classes"].tolist()]
            self._voi = payload["voi"].astype(np.float32)
            self.mission = str(payload["mission"].item()) if "mission" in payload else ""
        self.num_bins = int(self._tiles.shape[0])
        self.bin_width_deg = 360.0 / float(self.num_bins)

    def observe(self, angle_deg: float) -> tuple[np.ndarray, str, float]:
        index = int((angle_deg % 360.0) / self.bin_width_deg) % self.num_bins
        return self._tiles[index], self._classes[index], float(self._voi[index])

    @property
    def voi_scale(self) -> float:
        """Largest value-of-information weight present in the mission grid."""
        return float(self._voi.max()) if self._voi.size else 0.0


class FleetSchedulingEnvironment:
    """Steps a real fleet forward and produces CPSS policy observations."""

    def __init__(
        self,
        members: Sequence[FleetMember],
        station: GroundStation,
        grid: TileGrid,
        power: PowerModel,
        *,
        step_seconds: float,
        isl_range_km: float,
        max_neighbors: int,
        elevation_threshold_deg: float,
        start_time: datetime | None = None,
    ) -> None:
        if not members:
            raise ValueError("A scheduling run needs at least one satellite")
        self.members = list(members)
        self.station = station
        self.grid = grid
        self.power = power
        self.step_seconds = float(step_seconds)
        self.isl_range_km = float(isl_range_km)
        self.max_neighbors = int(max_neighbors)
        self.elevation_threshold_deg = float(elevation_threshold_deg)

        self._timescale = load.timescale()
        self._observer = wgs84.latlon(
            station.latitude_deg,
            station.longitude_deg,
            elevation_m=station.elevation_m,
        )
        self._start_time = (start_time or datetime.now(timezone.utc)).astimezone(timezone.utc)
        self.reset()

    # ── lifecycle ────────────────────────────────────────────────────────
    def reset(self, start_time: datetime | None = None) -> list[SatelliteState]:
        if start_time is not None:
            self._start_time = start_time.astimezone(timezone.utc)
        self.step_index = 0
        self.moment = self._start_time
        self.states = [
            SatelliteState(
                norad_id=member.norad_id,
                name=member.name,
                role=member.role,
                instrument=member.instrument,
                battery_wh=self.power.battery_max_wh,
            )
            for member in self.members
        ]
        self._messages = np.zeros((len(self.members), ISL_MESSAGE_DIM), dtype=np.float32)
        self._refresh_geometry()
        return self.states

    # ── physics ──────────────────────────────────────────────────────────
    def _refresh_geometry(self) -> None:
        """Propagate every member to the current moment and update its state."""
        instant = self._timescale.from_datetime(self.moment)
        sun = _solar_direction(self.moment)

        for member, state in zip(self.members, self.states):
            geocentric = member.satellite.at(instant)
            position = np.asarray(geocentric.position.km, dtype=np.float64)
            subpoint = wgs84.subpoint(geocentric)

            state.position_km = position
            state.latitude_deg = float(subpoint.latitude.degrees)
            state.longitude_deg = float(subpoint.longitude.degrees)
            state.altitude_km = float(subpoint.elevation.km)
            state.orbital_angle_deg = (state.longitude_deg + 180.0) % 360.0
            state.eclipse = self._eclipse_flag(position, sun)

            topocentric = (member.satellite - self._observer).at(instant)
            state.elevation_deg = float(topocentric.altaz()[0].degrees)
            state.visible = state.elevation_deg > self.elevation_threshold_deg

            _, tile_class, tile_voi = self.grid.observe(state.orbital_angle_deg)
            state.tile_class = tile_class
            state.tile_voi = tile_voi

    @staticmethod
    def _eclipse_flag(position_km: np.ndarray, sun_unit: np.ndarray) -> float:
        """Cylindrical shadow test, matching the training simulator."""
        radius = float(np.linalg.norm(position_km))
        if radius <= 0.0:
            return 0.0
        projection = float(np.dot(position_km / radius, sun_unit))
        perpendicular = radius * math.sqrt(max(0.0, 1.0 - projection**2))
        return 1.0 if projection < 0.0 and perpendicular < EARTH_RADIUS_KM else 0.0

    # ── observations ─────────────────────────────────────────────────────
    def observations(self) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
        """Batched observations for the whole fleet: images, telemetry, ISL."""
        count = len(self.members)
        images = np.zeros((count, 3, 64, 64), dtype=np.float32)
        telemetry = np.zeros((count, 5), dtype=np.float32)
        neighbours = np.zeros((count, self.max_neighbors, ISL_MESSAGE_DIM), dtype=np.float32)

        for index, state in enumerate(self.states):
            tile, _, _ = self.grid.observe(state.orbital_angle_deg)
            images[index] = tile
            telemetry[index] = (
                np.clip(state.battery_wh / self.power.battery_max_wh, 0.0, 1.0),
                state.eclipse,
                np.clip((state.elevation_deg + 90.0) / 180.0, 0.0, 1.0),
                np.clip(state.position_km[0] / POSITION_NORMALISER_KM, -1.0, 1.0),
                np.clip(state.position_km[1] / POSITION_NORMALISER_KM, -1.0, 1.0),
            )

            slot = 0
            for other, other_state in enumerate(self.states):
                if other == index or slot >= self.max_neighbors:
                    continue
                separation = float(np.linalg.norm(state.position_km - other_state.position_km))
                if separation <= self.isl_range_km:
                    neighbours[index, slot] = self._messages[other]
                slot += 1

        return images, telemetry, neighbours

    def links(self) -> list[tuple[int, int, float]]:
        """Index pairs currently within ISL range, with their separation."""
        connected: list[tuple[int, int, float]] = []
        for first in range(len(self.states)):
            for second in range(first + 1, len(self.states)):
                separation = float(
                    np.linalg.norm(self.states[first].position_km - self.states[second].position_km)
                )
                if separation <= self.isl_range_km:
                    connected.append((first, second, separation))
        return connected

    # ── stepping ─────────────────────────────────────────────────────────
    def step(
        self,
        sense_flags: Sequence[bool],
        transmit_flags: Sequence[bool],
        messages: np.ndarray,
    ) -> list[dict[str, Any]]:
        """Apply one decision round and advance the clock.

        Returns a per-satellite outcome record describing what the decision
        actually achieved, before the fleet is propagated to the next step.
        """
        outcomes: list[dict[str, Any]] = []

        for index, state in enumerate(self.states):
            sensing = bool(sense_flags[index]) and state.alive
            requested_transmit = bool(transmit_flags[index]) and state.alive
            # A downlink only happens inside a real contact window.
            transmitting = requested_transmit and state.visible

            draw = self.power.bus_w + self.power.sensor_w
            if sensing:
                draw += self.power.imager_w
            if transmitting:
                draw += self.power.transmit_w
            recharge = self.power.solar_w * (1.0 - state.eclipse)

            if state.alive:
                state.battery_wh += ((recharge - draw) * self.step_seconds) / 3600.0
                state.battery_wh = float(np.clip(state.battery_wh, 0.0, self.power.battery_max_wh))
                if state.battery_wh <= self.power.kill_wh:
                    state.alive = False

            delivered_voi = state.tile_voi if transmitting else 0.0
            hours = self.step_seconds / 3600.0
            # Reported separately so efficiency can be charged against the
            # energy the scheduler actually controls, per the published metric.
            outcomes.append(
                {
                    "sensing": sensing,
                    "transmit_requested": requested_transmit,
                    "transmitting": transmitting,
                    "delivered_voi": float(delivered_voi),
                    "energy_wh": float(draw * hours),
                    "bus_energy_wh": float((self.power.bus_w + self.power.sensor_w) * hours),
                    "imager_energy_wh": float(self.power.imager_w * hours) if sensing else 0.0,
                    "tx_energy_wh": float(self.power.transmit_w * hours) if transmitting else 0.0,
                    "tile_class": state.tile_class,
                    "tile_voi": float(state.tile_voi),
                    "visible": state.visible,
                    "alive": state.alive,
                }
            )

        self._messages = np.asarray(messages, dtype=np.float32).reshape(
            len(self.members), ISL_MESSAGE_DIM
        )
        self.step_index += 1
        self.moment = self.moment + timedelta(seconds=self.step_seconds)
        self._refresh_geometry()
        return outcomes
