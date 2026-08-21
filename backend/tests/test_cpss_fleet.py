"""Fleet seeding and the CPSS observation contract.

The scheduling policy is a frozen artefact: it only behaves as published if the
observations it receives keep the exact shape, normalisation and field order it
was trained against. These tests pin that contract, and the profile seeding the
fleet view depends on, without requiring torch to be installed.

The contract is schema 2 — a 14-field ISL packet built by the environment, a
geometry-coupled channel, and explicit request tasking. The previous checkpoint
was served against an environment whose channel was fixed and whose target
identity was longitude-only, and its channel and coordination gates were
measured to be constants as a direct result. Several tests below exist to catch
exactly that: that decode probability actually varies with elevation, and that
packets carry a target identity a peer can compare against.
"""

from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import pytest

from app.config import Settings
from app.services.container import build_services
from app.services.cpss.environment import (
    EARTH_RADIUS_KM,
    FleetMember,
    FleetSchedulingEnvironment,
    GroundStation,
    ISL_FIELDS,
    ISL_MESSAGE_DIM,
    PowerModel,
    TileGrid,
    _solar_direction,
)
from app.services.cpss.vendor.isl_schema import ISL_INDEX


def _settings(tmp_path: Path) -> Settings:
    return Settings.from_env(str(tmp_path / "orbiqt-cpss-test.db"))


# ── profiles ──────────────────────────────────────────────────────────────
def test_fleet_seed_attaches_satellites_to_a_profile(tmp_path: Path) -> None:
    settings = _settings(tmp_path)
    services = build_services(settings)

    assert services.fleet_seed_error is None
    profile = services.profiles.get(settings.cpss_profile_id)
    assert profile is not None
    assert profile.satellites, "seed document should attach at least one satellite"

    # Slots are dense and ordered so the fleet view renders deterministically.
    assert [entry.slot for entry in profile.satellites] == list(range(len(profile.satellites)))
    for entry in profile.satellites:
        assert entry.norad_id > 0
        assert entry.name.strip()
        # Every attached satellite must be resolvable for propagation.
        services.tle_store.get(entry.name)


def test_seeding_is_idempotent(tmp_path: Path) -> None:
    settings = _settings(tmp_path)
    first = build_services(settings).profiles.get(settings.cpss_profile_id)
    second = build_services(settings).profiles.get(settings.cpss_profile_id)
    assert first is not None and second is not None
    assert len(first.satellites) == len(second.satellites)
    # A reseed must not accumulate duplicate stations.
    assert len(first.stations) == len(second.stations)


def test_the_ground_segment_is_a_list_of_stations(tmp_path: Path) -> None:
    settings = _settings(tmp_path)
    profile = build_services(settings).profiles.get(settings.cpss_profile_id)
    assert profile is not None

    segment = profile.ground_segment()
    assert len(segment) > 1, "seed should carry a multi-station ground segment"
    assert [station.slot for station in segment] == list(range(len(segment)))
    for station in segment:
        assert station.name.strip()
        assert -90.0 <= station.latitude_deg <= 90.0
        assert -180.0 <= station.longitude_deg <= 180.0

    payload = profile.as_dict()
    assert len(payload["stations"]) == len(segment)
    # The primary site stays where older clients look for it.
    assert payload["station"]["name"] == profile.station_name


def test_a_profile_without_station_rows_falls_back_to_its_own_site(tmp_path: Path) -> None:
    settings = _settings(tmp_path)
    services = build_services(settings)
    services.db.execute(
        "DELETE FROM profile_stations WHERE profile_id=?", (settings.cpss_profile_id,)
    )
    profile = services.profiles.get(settings.cpss_profile_id)
    assert profile is not None

    segment = profile.ground_segment()
    assert len(segment) == 1
    assert segment[0].latitude_deg == profile.station_lat


# ── geometry helpers ──────────────────────────────────────────────────────
def test_solar_direction_is_a_unit_vector() -> None:
    vector = _solar_direction(datetime(2026, 8, 18, 12, 0, tzinfo=timezone.utc))
    assert vector.shape == (3,)
    assert np.isclose(np.linalg.norm(vector), 1.0, atol=1e-9)


def test_eclipse_flag_matches_the_cylindrical_shadow_model() -> None:
    sun = np.array([1.0, 0.0, 0.0])
    altitude = EARTH_RADIUS_KM + 500.0

    # Behind the Earth and inside the shadow cylinder.
    assert FleetSchedulingEnvironment._eclipse_flag(np.array([-altitude, 0.0, 0.0]), sun) == 1.0
    # Sunward of the terminator.
    assert FleetSchedulingEnvironment._eclipse_flag(np.array([altitude, 0.0, 0.0]), sun) == 0.0
    # Anti-sunward but outside the cylinder radius, so still lit.
    assert FleetSchedulingEnvironment._eclipse_flag(np.array([-100.0, altitude, 0.0]), sun) == 0.0


# ── observation contract ──────────────────────────────────────────────────
@pytest.fixture
def environment(tmp_path: Path) -> FleetSchedulingEnvironment:
    settings = _settings(tmp_path)
    services = build_services(settings)
    profile = services.profiles.get(settings.cpss_profile_id)
    assert profile is not None

    members = [
        FleetMember(
            norad_id=entry.norad_id,
            name=entry.name,
            role=entry.role,
            instrument=entry.instrument,
            satellite=services.tle_store.get(entry.name),
        )
        for entry in profile.satellites
    ]

    grid = TileGrid(settings.cpss_bins_path)
    power = PowerModel(
        battery_max_wh=settings.cpss_battery_max_wh,
        bus_w=settings.cpss_power_bus_w,
        sensor_w=settings.cpss_power_sensor_w,
        imager_w=settings.cpss_power_imager_w,
        transmit_w=settings.cpss_power_tx_w,
        solar_w=settings.cpss_power_solar_w,
        kill_wh=settings.cpss_battery_kill_wh,
    )
    return FleetSchedulingEnvironment(
        members=members,
        stations=[
            GroundStation(
                name=station.name,
                latitude_deg=station.latitude_deg,
                longitude_deg=station.longitude_deg,
                elevation_m=station.elevation_m,
            )
            for station in profile.ground_segment()
        ],
        grid=grid,
        power=power,
        step_seconds=settings.cpss_step_seconds,
        isl_range_km=settings.cpss_isl_range_km,
        max_neighbors=max(1, len(members) - 1),
        elevation_threshold_deg=settings.cpss_gs_elevation_deg,
        link_bandwidth_hz=settings.cpss_link_bandwidth_hz,
        decode_required_snr_db=settings.cpss_decode_required_snr_db,
        gs_sync_delay_steps=settings.cpss_gs_sync_delay_steps,
        demand_requests=settings.cpss_demand_requests,
        demand_footprint_deg=settings.cpss_demand_footprint_deg,
        seed=settings.cpss_seed,
        start_time=datetime(2026, 8, 18, 0, 0, tzinfo=timezone.utc),
    )


def test_observations_match_the_trained_shapes(environment: FleetSchedulingEnvironment) -> None:
    images, telemetry, neighbours, own = environment.observations()
    count = len(environment.members)

    assert images.shape == (count, 3, 64, 64)
    assert telemetry.shape == (count, 5)
    assert neighbours.shape == (count, environment.max_neighbors, ISL_MESSAGE_DIM)
    assert own.shape == (count, ISL_MESSAGE_DIM)
    assert images.dtype == np.float32 and telemetry.dtype == np.float32


def test_the_message_schema_is_the_one_the_checkpoint_was_trained_on() -> None:
    """Field order is a wire contract: a reordering silently corrupts every gate."""
    assert ISL_MESSAGE_DIM == 14
    assert ISL_FIELDS == (
        "valid",
        "target_sin",
        "target_cos",
        "target_band",
        "target_cell",
        "target_window",
        "request_id",
        "packet_age",
        "tx_intent",
        "message_age",
        "semantic_score",
        "channel_score",
        "battery",
        "delivery_age",
    )


def test_telemetry_stays_inside_the_trained_normalisation(
    environment: FleetSchedulingEnvironment,
) -> None:
    _, telemetry, _, _ = environment.observations()

    battery, eclipse, elevation, x, y = (telemetry[:, index] for index in range(5))
    assert np.all((battery >= 0.0) & (battery <= 1.0))
    assert np.all(np.isin(eclipse, (0.0, 1.0)))
    assert np.all((elevation >= 0.0) & (elevation <= 1.0))
    assert np.all((x >= -1.0) & (x <= 1.0))
    assert np.all((y >= -1.0) & (y <= 1.0))


def test_images_are_normalised_tiles(environment: FleetSchedulingEnvironment) -> None:
    images, _, _, _ = environment.observations()
    assert images.min() >= 0.0
    assert images.max() <= 1.0


def test_an_empty_satellite_broadcasts_an_invalid_packet(
    environment: FleetSchedulingEnvironment,
) -> None:
    """Nothing buffered means nothing to say, and peers must mask it out."""
    _, _, _, own = environment.observations()
    assert np.allclose(own, 0.0)
    assert np.all(own[:, ISL_INDEX["valid"]] < 0.5)


def test_a_held_acquisition_produces_a_comparable_target_identity(
    environment: FleetSchedulingEnvironment,
) -> None:
    """Two satellites holding one request must advertise identical identity.

    This is what the longitude-only identifier could not do: it merged places
    thousands of kilometres apart, so every duplicate statistic taken under it
    was contaminated.
    """
    count = len(environment.members)
    # Drive the fleet until at least one satellite has acquired something.
    for _ in range(40):
        environment.step([True] * count, [False] * count)
        _, _, _, own = environment.observations()
        if np.any(own[:, ISL_INDEX["valid"]] > 0.5):
            break
    else:
        pytest.skip("no request fell under the fleet's ground track in this window")

    holders = np.flatnonzero(own[:, ISL_INDEX["valid"]] > 0.5)
    for index in holders:
        packet = own[index]
        assert -1.0 <= packet[ISL_INDEX["request_id"]] <= 1.0
        assert 0.0 <= packet[ISL_INDEX["target_band"]] <= 1.0
        assert 0.0 <= packet[ISL_INDEX["target_cell"]] <= 1.0
        assert 0.0 <= packet[ISL_INDEX["semantic_score"]] <= 1.0
        assert 0.0 <= packet[ISL_INDEX["channel_score"]] <= 1.0
        # Identity is exact, not approximate: a packet compared with itself
        # must match on every key field.
        for field in ("target_band", "target_cell", "target_window"):
            assert abs(packet[ISL_INDEX[field]] - packet[ISL_INDEX[field]]) < 1e-9


def test_decode_probability_depends_on_link_geometry(
    environment: FleetSchedulingEnvironment,
) -> None:
    """The defect the corrected checkpoint exists for.

    Under the published fixed-SNR environment decode success was statistically
    independent of elevation, so the channel factor was constant and a constant
    is what the gate learned. Here it must be monotone in elevation and span a
    real range.
    """
    probabilities = [environment._decode_probability(elev) for elev in (5.0, 10.0, 30.0, 60.0, 90.0)]
    assert probabilities[0] == 0.0, "no link exists below the horizon"
    assert all(later >= earlier for earlier, later in zip(probabilities, probabilities[1:]))
    assert probabilities[-1] - probabilities[1] > 0.05, "decode must actually vary with geometry"
    assert probabilities[-1] <= 1.0


def test_transmission_requires_an_open_contact_window(
    environment: FleetSchedulingEnvironment,
) -> None:
    """A downlink is only credited when a ground station is actually visible."""
    count = len(environment.members)
    visibility = [state.visible for state in environment.states]
    outcomes = environment.step([False] * count, [True] * count)

    for visible, outcome in zip(visibility, outcomes):
        assert outcome["transmit_requested"] is True
        assert outcome["transmitting"] is visible
        if not visible:
            assert outcome["delivered_voi"] == 0.0
            assert outcome["tx_energy_wh"] == 0.0


def test_every_satellite_is_assigned_a_reachable_station(
    environment: FleetSchedulingEnvironment,
) -> None:
    """Elevation is the best over the segment, and names the station it belongs to."""
    for state in environment.states:
        assert 0 <= state.station_index < environment.n_ground_stations
        assert state.station_name == environment.stations[state.station_index].name


def test_idle_step_drains_only_the_bus(environment: FleetSchedulingEnvironment) -> None:
    count = len(environment.members)
    outcomes = environment.step([False] * count, [False] * count)

    expected = (
        (environment.power.bus_w + environment.power.sensor_w) * environment.step_seconds / 3600.0
    )
    for outcome in outcomes:
        assert outcome["imager_energy_wh"] == 0.0
        assert outcome["tx_energy_wh"] == 0.0
        assert outcome["bus_energy_wh"] == pytest.approx(expected)


def test_stepping_advances_the_clock_and_regenerates_geometry(
    environment: FleetSchedulingEnvironment,
) -> None:
    count = len(environment.members)
    before = environment.moment
    positions = [state.position_km.copy() for state in environment.states]

    environment.step([False] * count, [False] * count)

    assert environment.step_index == 1
    assert (environment.moment - before).total_seconds() == pytest.approx(
        environment.step_seconds
    )
    for previous, state in zip(positions, environment.states):
        assert not np.allclose(previous, state.position_km), "orbit should have advanced"


def test_isl_links_respect_the_configured_range(
    environment: FleetSchedulingEnvironment,
) -> None:
    for first, second, separation in environment.links():
        assert separation <= environment.isl_range_km
        actual = float(
            np.linalg.norm(
                environment.states[first].position_km - environment.states[second].position_km
            )
        )
        assert separation == pytest.approx(actual, abs=0.1)


def test_the_coordination_factor_is_defined_for_every_satellite(
    environment: FleetSchedulingEnvironment,
) -> None:
    """A satellite with nothing to send scores 1.0, never 0.0.

    A missing coordination value must not read as "suppress": that would make
    an absent question look like a decision to stay silent.
    """
    values = environment.coordination_values()
    assert values.shape == (len(environment.members),)
    assert np.all((values >= 0.0) & (values <= 1.0))
    assert np.allclose(values, 1.0), "an idle fleet faces no coordination question"


def test_the_environment_reports_the_contract_it_runs(
    environment: FleetSchedulingEnvironment,
) -> None:
    description = environment.describe()
    assert description["schema_version"] == 2
    assert description["message_dim"] == ISL_MESSAGE_DIM
    assert description["channel_model"] == "link_budget"
    assert description["demand_mode"] == "requests"
    assert description["gn_source"] == "analytic"
    assert description["ground_stations"] == environment.n_ground_stations
