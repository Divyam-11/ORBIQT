"""A CPSS scheduling environment driven by real satellite elements.

The published CPSS results come from a Walker-Delta constellation propagated
with a Cowell+J2 integrator. This module keeps the *observation contract* the
trained policy expects while sourcing the orbital state from the real elements
of the satellites attached to an operator profile, propagated with the same
SGP4/skyfield stack the rest of the service already uses.

Schema 2 — the corrected environment
------------------------------------
The first version of this module served the pre-correction checkpoint, whose
channel and coordination gates were measured to be constants: the environment
fixed the codec SNR independently of geometry, so there was no channel factor
to learn, and target identity was longitude-only, so duplicate detection was
meaningless. The served checkpoint is now the corrected one, and this
environment supplies the three things it was trained against:

* **A geometry-coupled channel.** The downlink SNR comes from the S-band link
  budget at the current elevation, and a Rayleigh draw decides whether the
  instantaneous SNR clears the modem threshold. A frame lost to fading is
  consumed and its energy spent, so decode success genuinely depends on the
  channel state.
* **Explicit tasking.** A finite population of Earth-observation requests with
  footprints, deadlines, priorities and delivery quotas. A capture only counts
  when it serves an outstanding request, which is what lets several satellites
  compete over the same unit of work.
* **A 14-field ISL packet built by the environment**, not invented by the
  policy, carrying target identity, the previous step's transmit intent, the
  sender's own gate scores and its belief about what the ground already holds.

The observation contract, reproduced exactly:

    image       float32[3, 64, 64]  EuroSAT tile for the current orbital bin
    telemetry   float32[5]          [battery/B_max, eclipse, (elev+90)/180,
                                     x/7000, y/7000]
    neighbours  float32[K, 14]      ISL packets heard from in-range peers
    own_message float32[14]         this satellite's own outgoing packet

Ground segment
--------------
A profile may own several ground stations. A satellite's elevation is the best
elevation to any of them, and the station it is actually talking to keeps its
own delivery ledger; stations reconcile over terrestrial backhaul after
``gs_sync_delay_steps``. Two stations therefore disagree for a while, which is
what a real ground segment costs and is exactly the belief error the
coordination factor has to survive.

One deliberate departure from the training simulator: a downlink is evaluated
against the geometry the decision was made on, not the geometry one step later.
The training environment applied physics first and scored the transmission
against the *next* elevation, a half-step lag that is invisible in aggregate
metrics but would make every streamed frame internally inconsistent. Gate
probabilities are computed from the observation either way, so gate behaviour
is unaffected.
"""

from __future__ import annotations

import math
from collections import deque
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Sequence

import numpy as np
from skyfield.api import EarthSatellite, load, wgs84

from .vendor.belief import (
    BYTES_DELTA_ENTRY,
    BeliefRecord,
    BeliefStore,
    RequestAck,
    SOURCE_ACK,
    marginal_value,
    request_hash,
)
from .vendor.demand import DemandModel
from .vendor.isl_schema import (
    ISL_FIELDS,
    ISL_INDEX,
    ISL_MATCH_TOL,
    ISL_MESSAGE_DIM,
    ISL_REQUEST_MODULUS,
)
from .vendor.link_budget import LinkBudget

# Radius used by the cylindrical shadow test, in kilometres.
EARTH_RADIUS_KM = 6378.137
# Position normalisation divisor used by the trained observation encoder.
POSITION_NORMALISER_KM = 7000.0
# Schema the trained checkpoint was produced under.
SCHEMA_VERSION = 2
# Elevation below which no link exists at all, matching the training simulator.
HORIZON_ELEVATION_DEG = 5.0

__all__ = [
    "EARTH_RADIUS_KM",
    "FleetMember",
    "FleetSchedulingEnvironment",
    "GroundStation",
    "ISL_FIELDS",
    "ISL_MESSAGE_DIM",
    "PowerModel",
    "SCHEMA_VERSION",
    "SatelliteState",
    "TileGrid",
]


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
    station_index: int = 0
    station_name: str = ""
    eclipse: float = 0.0
    battery_wh: float = 0.0
    visible: bool = False
    alive: bool = True
    orbital_angle_deg: float = 0.0
    tile_class: str = ""
    tile_voi: float = 0.0
    # Decode probability of the link as it stands, which is what the channel
    # factor is calibrated against and what the ISL packet advertises.
    decode_probability: float = 0.0
    # Head of the acquisition buffer: what a downlink this step would send.
    buffered: int = 0
    held_request_id: int | None = None
    held_priority: float = 0.0
    held_age_steps: int = 0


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
        stations: Sequence[GroundStation],
        grid: TileGrid,
        power: PowerModel,
        *,
        step_seconds: float,
        isl_range_km: float,
        max_neighbors: int,
        elevation_threshold_deg: float,
        link_bandwidth_hz: float = 1e7,
        decode_required_snr_db: float = 3.0,
        target_cell_deg: float = 1.0,
        target_window_steps: int = 60,
        novelty_history_steps: int = 60,
        gs_sync_delay_steps: int = 30,
        belief_confidence_tau: float = 1e9,
        belief_max_age_steps: int = 600,
        demand_requests: int = 800,
        demand_footprint_deg: float = 2.0,
        demand_cluster_fraction: float = 0.5,
        demand_cluster_sigma_deg: float = 6.0,
        demand_deadline_steps: tuple[int, int] = (120, 600),
        buffer_max: int = 10,
        seed: int = 0,
        start_time: datetime | None = None,
    ) -> None:
        if not members:
            raise ValueError("A scheduling run needs at least one satellite")
        if not stations:
            raise ValueError("A scheduling run needs at least one ground station")
        self.members = list(members)
        self.stations = list(stations)
        self.grid = grid
        self.power = power
        self.step_seconds = float(step_seconds)
        self.isl_range_km = float(isl_range_km)
        self.max_neighbors = max(1, int(max_neighbors))
        self.elevation_threshold_deg = float(elevation_threshold_deg)
        self.decode_required_snr_db = float(decode_required_snr_db)
        self.buffer_max = int(buffer_max)
        self.seed = int(seed)

        # Target identity: a 2D equal-area cell rather than a longitude bin, so
        # two satellites over the same meridian in opposite hemispheres do not
        # share a target while imaging places thousands of kilometres apart.
        self.target_cell_deg = float(target_cell_deg)
        self._max_lon_cells = int(np.ceil(360.0 / (self.target_cell_deg * 0.05))) + 1
        self._n_lat_bands = int(180.0 // self.target_cell_deg) + 1
        self.target_window_steps = max(1, int(target_window_steps))
        self.novelty_history_steps = max(1, int(novelty_history_steps))
        self.gs_sync_delay_steps = max(0, int(gs_sync_delay_steps))
        self.belief_confidence_tau = float(belief_confidence_tau)
        self.belief_max_age_steps = int(belief_max_age_steps)
        self.demand_requests = int(demand_requests)
        self.demand_footprint_deg = float(demand_footprint_deg)
        self.demand_cluster_fraction = float(demand_cluster_fraction)
        self.demand_cluster_sigma_deg = float(demand_cluster_sigma_deg)
        low, high = demand_deadline_steps
        self.demand_deadline_steps = (int(low), max(int(low), int(high)))

        # Geometry-coupled channel. The bandwidth is the one the published
        # operating point was trained under; everything else is the S-band
        # CubeSat reference budget.
        self.link_budget = LinkBudget(bandwidth_hz=float(link_bandwidth_hz))
        # The training constellation was a single shell at 500 km, so one
        # altitude served the whole fleet. A real roster is not: Sentinel-2
        # flies at 786 km and Landsat at 705, which is 1.4 dB of link budget
        # between them. Each satellite's slant range therefore comes from its
        # own propagated altitude.
        self.reference_altitude_km = 500.0
        # Fleet mean, reported rather than used by the channel.
        self.mean_altitude_km = 500.0

        self._timescale = load.timescale()
        self._observers = [
            wgs84.latlon(
                station.latitude_deg,
                station.longitude_deg,
                elevation_m=station.elevation_m,
            )
            for station in self.stations
        ]
        self._start_time = (start_time or datetime.now(timezone.utc)).astimezone(timezone.utc)
        self.reset()

    @property
    def n_ground_stations(self) -> int:
        return len(self.stations)

    # ── lifecycle ────────────────────────────────────────────────────────
    def reset(self, start_time: datetime | None = None) -> list[SatelliteState]:
        if start_time is not None:
            self._start_time = start_time.astimezone(timezone.utc)
        self.step_index = 0
        self.moment = self._start_time

        # Separate streams so task generation never perturbs channel draws.
        self._channel_rng = np.random.default_rng(self.seed)
        demand_rng = np.random.default_rng(self.seed + 1_000_003)
        self.demand = DemandModel(
            rng=demand_rng,
            location_fn=lambda la, lo: self._location_id(la, lo)[0],
            n_requests=self.demand_requests,
            footprint_deg=self.demand_footprint_deg,
            cluster_fraction=self.demand_cluster_fraction,
            cluster_sigma_deg=self.demand_cluster_sigma_deg,
            deadline_steps=self.demand_deadline_steps,
        )
        self.demand.reset(0)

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
        count = len(self.members)
        self._tile_buffer: list[deque] = [deque(maxlen=self.buffer_max) for _ in range(count)]
        self._broadcast: list[np.ndarray] = [
            np.zeros(ISL_MESSAGE_DIM, dtype=np.float32) for _ in range(count)
        ]
        self._isl_inbox: list[dict[int, np.ndarray]] = [{} for _ in range(count)]
        self._prev_tx_intent = [0.0] * count

        self._reset_ack_state()
        self._last_observed_step: dict[str, int] = {}
        self.isl_bytes = 0
        self.gossip_bytes = 0

        self._refresh_geometry()
        self._refresh_isl_messages()
        return self.states

    def _reset_ack_state(self) -> None:
        count = len(self.members)
        # What the whole ground segment holds. Evaluation truth only: no
        # satellite ever reads this.
        self._ack_ledger: dict[Any, int] = {}
        # One ledger per station, reconciled over the backhaul after a delay.
        self._station_ledger: list[dict[Any, int]] = [
            {} for _ in range(self.n_ground_stations)
        ]
        self._gs_sync_queue: list[tuple[int, Any, int]] = []
        # What each satellite believes, built only from contacts it has had.
        self._agent_ack_view: list[dict[Any, int]] = [{} for _ in range(count)]
        self._belief = [
            BeliefStore(
                confidence_tau=self.belief_confidence_tau,
                horizon_steps=self.novelty_history_steps,
            )
            for _ in range(count)
        ]
        # Per-station request progress, and the backhaul that reconciles it.
        self._station_request_state: list[dict[int, dict[str, Any]]] = [
            {} for _ in range(self.n_ground_stations)
        ]
        self._request_sync_queue: list[tuple[int, int, int, dict[str, Any]]] = []
        # Per-pair delta cursors, so a connected pair gossips only what changed
        # and a reconnecting pair resyncs.
        self._gossip_cursor: dict[tuple[int, int], int] = {}

    # ── target identity ──────────────────────────────────────────────────
    def _location_id(self, lat_deg: float, lon_deg: float) -> tuple[int, int]:
        """Equal-area ground cell containing a sub-satellite point.

        Latitude is banded uniformly; the longitude cell is widened by
        1/cos(lat) so cells keep a similar footprint instead of collapsing
        toward the poles. Returned as a single linear index so the identity
        survives an exact comparison after transmission.
        """
        step = self.target_cell_deg
        lat = float(np.clip(lat_deg, -89.999, 89.999))
        band = int((lat + 90.0) // step)
        n_bands = max(1, int(180.0 // step) + 1)

        mid_lat = (band + 0.5) * step - 90.0
        scale = max(math.cos(math.radians(mid_lat)), 0.05)
        lon_step = min(360.0, step / scale)
        n_lon = max(1, int(np.ceil(360.0 / lon_step)))
        lon = (float(lon_deg) + 180.0) % 360.0
        lon_cell = min(int(lon // lon_step), n_lon - 1)

        return band * self._max_lon_cells + lon_cell, n_bands

    # ── physics ──────────────────────────────────────────────────────────
    def _refresh_geometry(self) -> None:
        """Propagate every member to the current moment and update its state."""
        instant = self._timescale.from_datetime(self.moment)
        sun = _solar_direction(self.moment)
        altitudes: list[float] = []

        for index, (member, state) in enumerate(zip(self.members, self.states)):
            geocentric = member.satellite.at(instant)
            position = np.asarray(geocentric.position.km, dtype=np.float64)
            subpoint = wgs84.subpoint(geocentric)

            state.position_km = position
            state.latitude_deg = float(subpoint.latitude.degrees)
            state.longitude_deg = float(subpoint.longitude.degrees)
            state.altitude_km = float(subpoint.elevation.km)
            state.orbital_angle_deg = (state.longitude_deg + 180.0) % 360.0
            state.eclipse = self._eclipse_flag(position, sun)
            altitudes.append(state.altitude_km)

            # The satellite talks to whichever station is best placed for it.
            best_index, best_elevation = 0, -90.0
            for station_index, observer in enumerate(self._observers):
                topocentric = (member.satellite - observer).at(instant)
                elevation = float(topocentric.altaz()[0].degrees)
                if elevation > best_elevation:
                    best_index, best_elevation = station_index, elevation
            state.elevation_deg = best_elevation
            state.station_index = best_index
            state.station_name = self.stations[best_index].name
            state.visible = best_elevation > self.elevation_threshold_deg
            state.decode_probability = self._decode_probability(
                best_elevation, state.altitude_km
            )

            _, tile_class, tile_voi = self.grid.observe(state.orbital_angle_deg)
            state.tile_class = tile_class
            state.tile_voi = tile_voi

            buffer = self._tile_buffer[index]
            state.buffered = len(buffer)
            if buffer:
                _, priority, capture_step, _, request_id = buffer[0]
                state.held_request_id = request_id
                state.held_priority = float(priority)
                state.held_age_steps = int(self.step_index - capture_step)
            else:
                state.held_request_id = None
                state.held_priority = 0.0
                state.held_age_steps = 0

        if altitudes:
            self.mean_altitude_km = float(np.mean(altitudes))

    @staticmethod
    def _eclipse_flag(position_km: np.ndarray, sun_unit: np.ndarray) -> float:
        """Cylindrical shadow test, matching the training simulator."""
        radius = float(np.linalg.norm(position_km))
        if radius <= 0.0:
            return 0.0
        projection = float(np.dot(position_km / radius, sun_unit))
        perpendicular = radius * math.sqrt(max(0.0, 1.0 - projection**2))
        return 1.0 if projection < 0.0 and perpendicular < EARTH_RADIUS_KM else 0.0

    def _decode_probability(self, elevation_deg: float, altitude_km: float | None = None) -> float:
        """Probability this link clears the modem threshold, under Rayleigh."""
        if elevation_deg <= HORIZON_ELEVATION_DEG:
            return 0.0
        mean_snr_db = self._mean_snr_db(elevation_deg, altitude_km)
        # |h|^2 ~ Exp(1), so P(clear) = exp(-10^((required - mean)/10)).
        return float(np.exp(-(10.0 ** ((self.decode_required_snr_db - mean_snr_db) / 10.0))))

    def _mean_snr_db(self, elevation_deg: float, altitude_km: float | None = None) -> float:
        """Mean received SNR for a link at this elevation, from the budget."""
        altitude = float(altitude_km if altitude_km else self.reference_altitude_km)
        return float(
            self.link_budget.snr_at_elevation(max(altitude, 1.0), float(elevation_deg))[0]
        )

    # ── ISL message layer ────────────────────────────────────────────────
    def _delivery_key(self, target_id: tuple[int, int]) -> tuple[int, int]:
        """Key that decides whether two deliveries duplicate each other."""
        return target_id

    def _build_message(self, index: int) -> np.ndarray:
        """This satellite's outgoing ISL packet, from state it legitimately holds."""
        message = np.zeros(ISL_MESSAGE_DIM, dtype=np.float32)
        buffer = self._tile_buffer[index]
        if not buffer:
            return message  # valid stays 0; peers must mask this out

        _, priority, capture_step, target_id, request_id = buffer[0]
        cell, window = target_id
        # The two components of the linear cell index travel as separate fields
        # so each keeps a quantisation step comfortably above the match
        # tolerance; a single normalised index over ~1.3M cells would not, and
        # distinct targets would compare as equal.
        band = cell // self._max_lon_cells
        lon_cell = cell % self._max_lon_cells
        angle = 2.0 * math.pi * lon_cell / self._max_lon_cells
        state = self.states[index]
        key = self._delivery_key(target_id)

        believed = self._agent_ack_view[index].get(key)
        delivery_age = (
            1.0
            if believed is None
            else float(
                np.clip((self.step_index - believed) / self.novelty_history_steps, 0.0, 1.0)
            )
        )

        message[ISL_INDEX["valid"]] = 1.0
        message[ISL_INDEX["target_sin"]] = math.sin(angle)
        message[ISL_INDEX["target_cos"]] = math.cos(angle)
        message[ISL_INDEX["target_band"]] = band / float(self._n_lat_bands)
        message[ISL_INDEX["target_cell"]] = lon_cell / float(self._max_lon_cells)
        message[ISL_INDEX["target_window"]] = (window % 4096) / 4096.0
        # -1 encodes "untasked", which cannot collide with any real request
        # because ids are non-negative.
        message[ISL_INDEX["request_id"]] = (
            (request_id % ISL_REQUEST_MODULUS) / ISL_REQUEST_MODULUS
            if request_id is not None
            else -1.0
        )
        message[ISL_INDEX["packet_age"]] = float(
            np.clip((self.step_index - capture_step) / self.novelty_history_steps, 0.0, 1.0)
        )
        # Previous step's decision: advertising this step's would be a leak.
        message[ISL_INDEX["tx_intent"]] = float(self._prev_tx_intent[index])
        message[ISL_INDEX["message_age"]] = 0.0  # set on receipt
        message[ISL_INDEX["semantic_score"]] = float(np.clip(priority / 100.0, 0.0, 1.0))
        message[ISL_INDEX["channel_score"]] = state.decode_probability
        message[ISL_INDEX["battery"]] = float(
            np.clip(state.battery_wh / self.power.battery_max_wh, 0.0, 1.0)
        )
        message[ISL_INDEX["delivery_age"]] = delivery_age
        return message

    def _refresh_isl_messages(self) -> None:
        """Generate outgoing packets and deliver them to peers in range.

        A packet heard this step has age 1. A peer that has drifted out of
        range keeps its last heard packet, whose age grows, so the coordination
        factor sees stale information as stale rather than as truth.
        """
        self._broadcast = [self._build_message(index) for index in range(len(self.members))]

        max_age = float(self.novelty_history_steps)
        for index, state in enumerate(self.states):
            inbox = self._isl_inbox[index]
            for peer, peer_state in enumerate(self.states):
                if peer == index:
                    continue
                separation = float(np.linalg.norm(state.position_km - peer_state.position_km))
                if separation <= self.isl_range_km:
                    packet = self._broadcast[peer]
                    if packet[ISL_INDEX["valid"]] < 0.5:
                        # Nothing to say: an empty sender transmits no packet,
                        # so any stale copy the receiver holds is dropped.
                        inbox.pop(peer, None)
                        continue
                    packet = packet.copy()
                    packet[ISL_INDEX["message_age"]] = 1.0 / max_age
                    inbox[peer] = packet
                    self.isl_bytes += ISL_MESSAGE_DIM * 4
                elif peer in inbox:
                    cached = inbox[peer]
                    aged = cached[ISL_INDEX["message_age"]] + 1.0 / max_age
                    if aged >= 1.0:
                        del inbox[peer]  # too old to be worth anything
                    else:
                        cached[ISL_INDEX["message_age"]] = aged

    # ── acknowledgement propagation ──────────────────────────────────────
    def _ledger_prune(self, ledger: dict[Any, int]) -> None:
        cutoff = self.step_index - self.novelty_history_steps
        for key in [key for key, value in ledger.items() if value < cutoff]:
            del ledger[key]

    def _propagate_acks(self) -> None:
        """Distribute delivery acknowledgements the way a real fleet would.

        A satellite in contact syncs with the station it is actually talking
        to. Out of contact it can still hear peers within ISL range, so
        knowledge spreads with a delay rather than instantly. Nothing here is
        an oracle: every entry a satellite holds arrived over a link it had.
        """
        self._ledger_prune(self._ack_ledger)
        for ledger in self._station_ledger:
            self._ledger_prune(ledger)

        # Terrestrial backhaul: a delivery becomes known to the other stations
        # only after the configured delay.
        due = [item for item in self._gs_sync_queue if item[0] <= self.step_index]
        if due:
            self._gs_sync_queue = [i for i in self._gs_sync_queue if i[0] > self.step_index]
            for _, key, delivered_at in due:
                for ledger in self._station_ledger:
                    if ledger.get(key, -(10**9)) < delivered_at:
                        ledger[key] = delivered_at

        for index, state in enumerate(self.states):
            view = self._agent_ack_view[index]
            self._ledger_prune(view)
            if state.elevation_deg <= HORIZON_ELEVATION_DEG:
                continue
            station = self._station_ledger[state.station_index]
            for key, step in station.items():
                if view.get(key, -(10**9)) < step:
                    view[key] = step

        self._propagate_request_belief()

        # Second-hand acknowledgements over ISL, so knowledge spreads late
        # rather than instantly.
        merged = []
        for index, state in enumerate(self.states):
            combined = dict(self._agent_ack_view[index])
            for peer, peer_state in enumerate(self.states):
                if peer == index:
                    continue
                if float(np.linalg.norm(state.position_km - peer_state.position_km)) > self.isl_range_km:
                    continue
                for key, step in self._agent_ack_view[peer].items():
                    if combined.get(key, -(10**9)) < step:
                        combined[key] = step
            merged.append(combined)
        self._agent_ack_view = merged

    def _propagate_request_belief(self) -> None:
        """Move request belief the only two ways it can legitimately move.

        A satellite in contact receives that station's acknowledgements. Out of
        contact it can still hear peers inside ISL range, so knowledge spreads
        second-hand and late. A satellite that is neither in contact nor in
        range learns nothing, and its belief ages.
        """
        due = [item for item in self._request_sync_queue if item[0] <= self.step_index]
        if due:
            self._request_sync_queue = [
                i for i in self._request_sync_queue if i[0] > self.step_index
            ]
            for _, origin, request_id, entry in due:
                for station_index, station in enumerate(self._station_request_state):
                    if station_index == origin:
                        continue
                    held = station.get(request_id)
                    if held is None or entry["count"] > held["count"]:
                        station[request_id] = dict(entry)

        for index, state in enumerate(self.states):
            store = self._belief[index]
            store.prune(self.step_index, self.belief_max_age_steps)
            if state.elevation_deg <= HORIZON_ELEVATION_DEG:
                continue
            for request_id, entry in self._station_request_state[state.station_index].items():
                store.apply_ack(self._ack_from_entry(request_id, entry, state.station_index),
                                self.step_index)

        # Gossip. Snapshot first so a record cannot cross two hops in one step,
        # which would let information outrun the links that carry it.
        snapshot = [dict(store.records) for store in self._belief]
        for index, state in enumerate(self.states):
            store = self._belief[index]
            for peer, peer_state in enumerate(self.states):
                if peer == index:
                    continue
                if float(np.linalg.norm(state.position_km - peer_state.position_km)) > self.isl_range_km:
                    continue
                # Delta summary: only what changed since this pair last spoke.
                cursor = self._gossip_cursor.get((index, peer), -1)
                for record in snapshot[peer].values():
                    if record.last_update_step <= cursor:
                        continue
                    self.gossip_bytes += BYTES_DELTA_ENTRY
                    # A hash-and-count entry can revise a request the receiver
                    # already knows the tasking for. It cannot introduce one,
                    # because k and the revisit interval are not on the wire.
                    if record.request_id not in store.records:
                        continue
                    store.apply_gossip(record, self.step_index, link_age=1)
                self._gossip_cursor[(index, peer)] = self.step_index

    @staticmethod
    def _ack_from_entry(request_id: int, entry: dict[str, Any], station_index: int) -> RequestAck:
        return RequestAck(
            request_id=request_id,
            request_hash=request_hash(request_id, entry["location_id"]),
            location_id=entry["location_id"],
            delivered_count=entry["count"],
            required_deliveries=entry["required"],
            revisit_steps=entry["revisit"],
            delivery_step=entry["last_delivery_step"],
            issued_step=entry["issued_step"],
            station_id=station_index,
        )

    # ── coordination factor ──────────────────────────────────────────────
    def coordination_candidates(self) -> dict[int, dict[str, Any]]:
        """Satellites holding something they could downlink right now."""
        candidates: dict[int, dict[str, Any]] = {}
        for index, state in enumerate(self.states):
            buffer = self._tile_buffer[index]
            if not state.alive or not buffer:
                continue
            if state.elevation_deg <= HORIZON_ELEVATION_DEG:
                continue
            _, priority, capture_step, target_id, request_id = buffer[0]
            served = self.demand.requests.get(request_id) if request_id is not None else None
            candidates[index] = {
                "key": self._delivery_key(target_id),
                "request_id": request_id,
                # Evaluation truth, never exposed to the policy.
                "fresh": served is not None and served.outstanding(self.step_index),
                "priority": float(priority),
                "held_steps": int(self.step_index - capture_step),
            }
        return candidates

    def _peer_rank(self, index: int, request_id: int | None) -> int:
        """How many peers this satellite believes will serve the request first.

        Read entirely from packets already in the inbox: their advertised
        request, predicted decode probability, the value they hold, how long
        they have held it and their battery.
        """
        if request_id is None:
            return 0
        own = self._broadcast[index]
        if own[ISL_INDEX["valid"]] < 0.5:
            return 0
        mine = (
            own[ISL_INDEX["channel_score"]],
            own[ISL_INDEX["semantic_score"]],
            own[ISL_INDEX["packet_age"]],
            own[ISL_INDEX["battery"]],
        )
        target = (request_id % ISL_REQUEST_MODULUS) / ISL_REQUEST_MODULUS

        rank = 0
        for packet in self._isl_inbox[index].values():
            if packet[ISL_INDEX["valid"]] < 0.5:
                continue
            if abs(packet[ISL_INDEX["request_id"]] - target) >= ISL_MATCH_TOL:
                continue
            theirs = (
                packet[ISL_INDEX["channel_score"]],
                packet[ISL_INDEX["semantic_score"]],
                packet[ISL_INDEX["packet_age"]],
                packet[ISL_INDEX["battery"]],
            )
            if theirs > mine:
                rank += 1
        return rank

    def coordination_values(self) -> np.ndarray:
        """The analytic coordination factor for every satellite, as [N].

        The deployed g^N is the marginal value of this transmission under the
        satellite's own belief: P(this frame adds ground value the team does
        not already have). It is computed from evidence the satellite
        legitimately holds — its acknowledgement history and the packets it
        received — so it is as decentralised as the learned gate it replaces.

        A satellite with nothing buffered, or nothing in view, is not facing a
        coordination question at all and scores 1.0: a missing value must never
        read as "suppress".
        """
        candidates = self.coordination_candidates()
        values = np.ones(len(self.members), dtype=np.float32)
        for index, entry in candidates.items():
            request_id = entry["request_id"]
            rank = self._peer_rank(index, request_id)
            values[index] = marginal_value(
                self._belief[index].get(request_id),
                rank,
                self.step_index,
                self.belief_confidence_tau,
            )
        return values

    def contention_groups(self) -> list[dict[str, Any]]:
        """Groups of satellites that hold the same outstanding request now.

        The unit of genuine sender election, reported so a run can say how
        often the coordination factor had anything to arbitrate rather than
        implying it from gate values.
        """
        candidates = self.coordination_candidates()
        by_request: dict[int, list[int]] = {}
        for index, entry in candidates.items():
            request_id = entry["request_id"]
            if request_id is None:
                continue
            by_request.setdefault(request_id, []).append(index)
        groups = []
        for request_id, members in by_request.items():
            if len(members) < 2:
                continue
            connected = any(
                float(
                    np.linalg.norm(
                        self.states[a].position_km - self.states[b].position_km
                    )
                )
                <= self.isl_range_km
                for i, a in enumerate(members)
                for b in members[i + 1 :]
            )
            groups.append(
                {
                    "request_id": int(request_id),
                    "members": [self.states[i].name for i in members],
                    "isl_connected": connected,
                    "outstanding": candidates[members[0]]["fresh"],
                }
            )
        return groups

    # ── observations ─────────────────────────────────────────────────────
    def observations(self) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
        """Batched observations: images, telemetry, ISL inbox, own packets."""
        count = len(self.members)
        images = np.zeros((count, 3, 64, 64), dtype=np.float32)
        telemetry = np.zeros((count, 5), dtype=np.float32)
        neighbours = np.zeros((count, self.max_neighbors, ISL_MESSAGE_DIM), dtype=np.float32)
        own = np.zeros((count, ISL_MESSAGE_DIM), dtype=np.float32)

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
            own[index] = self._broadcast[index]

            # Slots are stable per peer: a peer never heard from, or whose
            # packet has aged out, contributes an all-zero row whose `valid`
            # flag is 0.
            inbox = self._isl_inbox[index]
            slot = 0
            for peer in range(count):
                if peer == index:
                    continue
                if slot >= self.max_neighbors:
                    break
                packet = inbox.get(peer)
                if packet is not None:
                    neighbours[index, slot] = packet
                slot += 1

        return images, telemetry, neighbours, own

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
    ) -> list[dict[str, Any]]:
        """Apply one decision round and advance the clock.

        Returns a per-satellite outcome record describing what the decision
        actually achieved. The ISL packet is *not* an argument: under schema 2
        it is built by the environment from state the sender legitimately
        holds, so the policy consumes it rather than inventing it.
        """
        # Retire satisfied or expired requests and admit arrivals before
        # anything is applied, so the task population is live.
        self.demand.step(self.step_index)
        self.step_index += 1

        outcomes: list[dict[str, Any]] = []
        tx_decisions = [False] * len(self.members)

        # ── acquisition ──────────────────────────────────────────────────
        # Captures use the ground track the decision was made on.
        acquired: list[bool] = []
        for index, state in enumerate(self.states):
            sensing = bool(sense_flags[index]) and state.alive
            captured = False
            if sensing and len(self._tile_buffer[index]) < self.buffer_max:
                request = self.demand.best_visible(
                    state.latitude_deg, state.longitude_deg, self.step_index
                )
                # Under explicit tasking a capture only counts when it serves an
                # outstanding request. Untasked observation produces almost no
                # coordination opportunity at a realistic footprint.
                if request is not None:
                    self._belief[index].learn_tasking(
                        request.request_id,
                        request.location_id,
                        self.step_index,
                        required_deliveries=request.required_deliveries,
                        revisit_steps=request.revisit_steps,
                    )
                    self._tile_buffer[index].append(
                        (
                            state.tile_class,
                            float(request.priority),
                            self.step_index,
                            (request.location_id, request.request_id),
                            request.request_id,
                        )
                    )
                    captured = True
            acquired.append(captured)

        # ── power, downlink, and delivery ────────────────────────────────
        hours = self.step_seconds / 3600.0
        for index, state in enumerate(self.states):
            sensing = bool(sense_flags[index]) and state.alive
            requested_transmit = bool(transmit_flags[index]) and state.alive
            # A downlink only happens inside a real contact window.
            in_contact = requested_transmit and state.visible
            tx_decisions[index] = requested_transmit

            draw = self.power.bus_w + self.power.sensor_w
            if sensing:
                draw += self.power.imager_w
            if in_contact:
                draw += self.power.transmit_w
            recharge = self.power.solar_w * (1.0 - state.eclipse)

            if state.alive:
                state.battery_wh += (recharge - draw) * hours
                state.battery_wh = float(np.clip(state.battery_wh, 0.0, self.power.battery_max_wh))
                if state.battery_wh <= self.power.kill_wh:
                    state.alive = False

            delivered_voi = 0.0
            decoded: bool | None = None
            snr_db: float | None = None
            request_served: int | None = None
            duplicate = False
            empty_buffer = False

            if in_contact:
                buffer = self._tile_buffer[index]
                if not buffer:
                    # Keyed the transmitter with nothing to send: the energy is
                    # spent regardless.
                    empty_buffer = True
                else:
                    outcome = self._downlink(index, state)
                    delivered_voi = outcome["delivered_voi"]
                    decoded = outcome["decoded"]
                    snr_db = outcome["snr_db"]
                    request_served = outcome["request_served"]
                    duplicate = outcome["duplicate"]

            outcomes.append(
                {
                    "sensing": sensing,
                    "acquired": acquired[index],
                    "transmit_requested": requested_transmit,
                    "transmitting": in_contact,
                    "decoded": decoded,
                    "snr_db": snr_db,
                    "empty_buffer": empty_buffer,
                    "duplicate": duplicate,
                    "request_served": request_served,
                    "delivered_voi": float(delivered_voi),
                    "energy_wh": float(draw * hours),
                    "bus_energy_wh": float((self.power.bus_w + self.power.sensor_w) * hours),
                    "imager_energy_wh": float(self.power.imager_w * hours) if sensing else 0.0,
                    "tx_energy_wh": float(self.power.transmit_w * hours) if in_contact else 0.0,
                    "tile_class": state.tile_class,
                    "tile_voi": float(state.tile_voi),
                    "station": state.station_name,
                    "station_index": state.station_index,
                    "visible": state.visible,
                    "alive": state.alive,
                }
            )

        # ── advance and refresh what the fleet knows ─────────────────────
        self.moment = self.moment + timedelta(seconds=self.step_seconds)
        self._refresh_geometry()
        self._propagate_acks()
        # This step's transmit decisions become next step's advertised intent,
        # so peers never see an intent formed in the same simultaneous action.
        self._prev_tx_intent = [float(bool(flag)) for flag in tx_decisions]
        self._refresh_isl_messages()
        return outcomes

    def _downlink(self, index: int, state: SatelliteState) -> dict[str, Any]:
        """Pop the head of the buffer and send it through the channel."""
        _, priority, capture_step, target_id, request_id = self._tile_buffer[index].popleft()

        # The frame must survive the channel: mean SNR follows link geometry
        # and a Rayleigh draw decides whether the instantaneous SNR clears the
        # modem's decode threshold. A frame lost to outage is consumed and its
        # energy spent, which is what gives the channel factor a non-degenerate
        # outcome to represent.
        mean_snr_db = self._mean_snr_db(state.elevation_deg, state.altitude_km)
        fade_power = float(self._channel_rng.exponential(1.0))
        instantaneous = mean_snr_db + 10.0 * math.log10(max(fade_power, 1e-12))
        decoded = instantaneous >= self.decode_required_snr_db
        if not decoded:
            return {
                "delivered_voi": 0.0,
                "decoded": False,
                "snr_db": mean_snr_db,
                "request_served": None,
                "duplicate": False,
            }

        key = self._delivery_key(target_id)
        # A delivery the ground already holds inside the novelty window adds
        # nothing; it is reported rather than silently credited.
        previous = self._ack_ledger.get(key)
        duplicate = previous is not None and (self.step_index - previous) < self.novelty_history_steps

        steps_since = self.step_index - self._last_observed_step.get(state.tile_class, -100)
        freshness = 1.0 - math.exp(-0.05 * steps_since)
        delivered_voi = 0.0 if duplicate else float(priority) * freshness

        station_index = state.station_index
        self._ack_ledger[key] = self.step_index
        self._station_ledger[station_index][key] = self.step_index
        if self.n_ground_stations > 1:
            self._gs_sync_queue.append(
                (self.step_index + self.gs_sync_delay_steps, key, self.step_index)
            )
        # The sender knows first-hand what it just sent.
        self._agent_ack_view[index][key] = self.step_index
        self._last_observed_step[state.tile_class] = self.step_index

        served = self.demand.requests.get(request_id) if request_id is not None else None
        request_served = None
        if served is not None:
            served.record_delivery(self.step_index)
            request_served = int(request_id)

            required = int(getattr(served, "required_deliveries", 1) or 1)
            revisit = int(getattr(served, "revisit_steps", 0) or 0)
            location = int(getattr(served, "location_id", 0) or 0)
            held = self._station_request_state[station_index].get(request_id)
            entry = {
                "count": (held["count"] if held else 0) + 1,
                "last_delivery_step": self.step_index,
                "required": required,
                "revisit": revisit,
                "location_id": location,
                "issued_step": self.step_index,
            }
            self._station_request_state[station_index][request_id] = entry
            # The sender is in contact by construction, so it is told at once —
            # and told the station's total, which may exceed its own deliveries
            # because peers have served the same task.
            store = self._belief[index]
            store.record_own_delivery(
                request_id, location, self.step_index,
                required_deliveries=required, revisit_steps=revisit,
            )
            store.apply_ack(
                self._ack_from_entry(request_id, entry, station_index), self.step_index
            )
            if self.n_ground_stations > 1:
                self._request_sync_queue.append(
                    (
                        self.step_index + self.gs_sync_delay_steps,
                        station_index,
                        int(request_id),
                        dict(entry),
                    )
                )

        return {
            "delivered_voi": delivered_voi,
            "decoded": True,
            "snr_db": mean_snr_db,
            "request_served": request_served,
            "duplicate": duplicate,
        }

    # ── reporting ────────────────────────────────────────────────────────
    def describe(self) -> dict[str, Any]:
        """The environment contract, for recording alongside a run."""
        return {
            "schema_version": SCHEMA_VERSION,
            "message_dim": ISL_MESSAGE_DIM,
            "message_fields": list(ISL_FIELDS),
            "channel_model": "link_budget",
            "decode_required_snr_db": self.decode_required_snr_db,
            "link_bandwidth_hz": float(self.link_budget.bandwidth_hz),
            "redundancy_mode": "target",
            "target_cell_deg": self.target_cell_deg,
            "target_window_steps": self.target_window_steps,
            "novelty_history_steps": self.novelty_history_steps,
            "isl_max_range_km": self.isl_range_km,
            "ground_stations": self.n_ground_stations,
            "gs_sync_delay_steps": self.gs_sync_delay_steps,
            "demand_mode": "requests",
            "demand_requests": self.demand_requests,
            "demand_footprint_deg": self.demand_footprint_deg,
            "demand_cluster_fraction": self.demand_cluster_fraction,
            "demand_cluster_sigma_deg": self.demand_cluster_sigma_deg,
            "demand_deadline_steps": list(self.demand_deadline_steps),
            "belief_model": "request",
            "comm_summary_mode": "delta",
            "gn_source": "analytic",
            "gn_mode": "ack_gossip",
            "num_agents": len(self.members),
        }

    def demand_summary(self) -> dict[str, Any]:
        return {
            "active": len(self.demand.requests),
            "outstanding": self.demand.outstanding_count(self.step_index),
            "generated": self.demand.stats["generated"],
            "satisfied": self.demand.stats["satisfied"],
            "expired": self.demand.stats["expired"],
        }
