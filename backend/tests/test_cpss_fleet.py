"""Fleet seeding and the CPSS observation contract.

The scheduling policy is a frozen artefact: it only behaves as published if the
observations it receives keep the exact shape and normalisation it was trained
against. These tests pin that contract, and the profile seeding the fleet view
depends on, without requiring torch to be installed.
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
    ISL_MESSAGE_DIM,
    PowerModel,
    TileGrid,
    _solar_direction,
)


def _settings(tmp_path: Path) -> Settings:
    return Settings.from_env(str(tmp_path / "orbiqt-cpss-test.db"))


def _services(tmp_path: Path):
    return build_services(_settings(tmp_path))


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
        station=GroundStation(
            name=profile.station_name,
            latitude_deg=profile.station_lat,
            longitude_deg=profile.station_lon,
            elevation_m=profile.station_elevation_m,
        ),
        grid=grid,
        power=power,
        step_seconds=settings.cpss_step_seconds,
        isl_range_km=settings.cpss_isl_range_km,
        max_neighbors=settings.cpss_max_neighbors,
        elevation_threshold_deg=settings.cpss_gs_elevation_deg,
        start_time=datetime(2026, 8, 18, 0, 0, tzinfo=timezone.utc),
    )


def test_observations_match_the_trained_shapes(environment: FleetSchedulingEnvironment) -> None:
    images, telemetry, neighbours = environment.observations()
    count = len(environment.members)

    assert images.shape == (count, 3, 64, 64)
    assert telemetry.shape == (count, 5)
    assert neighbours.shape == (count, environment.max_neighbors, ISL_MESSAGE_DIM)
    assert images.dtype == np.float32 and telemetry.dtype == np.float32


def test_telemetry_stays_inside_the_trained_normalisation(
    environment: FleetSchedulingEnvironment,
) -> None:
    _, telemetry, _ = environment.observations()

    battery, eclipse, elevation, x, y = (telemetry[:, index] for index in range(5))
    assert np.all((battery >= 0.0) & (battery <= 1.0))
    assert np.all(np.isin(eclipse, (0.0, 1.0)))
    assert np.all((elevation >= 0.0) & (elevation <= 1.0))
    assert np.all((x >= -1.0) & (x <= 1.0))
    assert np.all((y >= -1.0) & (y <= 1.0))


def test_images_are_normalised_tiles(environment: FleetSchedulingEnvironment) -> None:
    images, _, _ = environment.observations()
    assert images.min() >= 0.0
    assert images.max() <= 1.0


def test_transmission_requires_an_open_contact_window(
    environment: FleetSchedulingEnvironment,
) -> None:
    """A downlink is only credited when the ground station is actually visible."""
    count = len(environment.members)
    messages = np.zeros((count, ISL_MESSAGE_DIM), dtype=np.float32)

    visibility = [state.visible for state in environment.states]
    outcomes = environment.step([False] * count, [True] * count, messages)

    for visible, outcome in zip(visibility, outcomes):
        assert outcome["transmit_requested"] is True
        assert outcome["transmitting"] is visible
        if not visible:
            assert outcome["delivered_voi"] == 0.0
            assert outcome["tx_energy_wh"] == 0.0


def test_idle_step_drains_only_the_bus(environment: FleetSchedulingEnvironment) -> None:
    count = len(environment.members)
    messages = np.zeros((count, ISL_MESSAGE_DIM), dtype=np.float32)
    outcomes = environment.step([False] * count, [False] * count, messages)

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
    messages = np.zeros((count, ISL_MESSAGE_DIM), dtype=np.float32)
    before = environment.moment
    positions = [state.position_km.copy() for state in environment.states]

    environment.step([False] * count, [False] * count, messages)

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
