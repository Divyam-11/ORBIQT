from __future__ import annotations

import math

import pytest

from app.physics import DEFAULT_PHYSICS, calculate_atmospheric_components, calculate_ionospheric_loss


def test_vhf_ionosphere_is_materially_larger_than_x_band() -> None:
    vhf = calculate_ionospheric_loss(0.1458, 45.0, 103.0, 2.0, DEFAULT_PHYSICS)
    x_band = calculate_ionospheric_loss(8.212, 45.0, 103.0, 2.0, DEFAULT_PHYSICS)

    assert vhf >= 1.0
    assert vhf / x_band > 1000.0
    assert x_band < 0.05


def test_ionospheric_loss_increases_as_elevation_falls() -> None:
    losses = [
        calculate_ionospheric_loss(0.1458, elevation, 103.0, 2.0, DEFAULT_PHYSICS)
        for elevation in (90.0, 45.0, 20.0, 10.0, 5.0)
    ]

    assert losses == sorted(losses)
    assert losses[-1] > losses[0]


def test_ionospheric_loss_increases_with_solar_flux() -> None:
    quiet = calculate_ionospheric_loss(0.1458, 90.0, 103.0, 2.0, DEFAULT_PHYSICS)
    active = calculate_ionospheric_loss(0.1458, 90.0, 200.0, 2.0, DEFAULT_PHYSICS)

    assert active > quiet


def test_kp_allowance_is_stepwise_not_interpolated() -> None:
    lower_band = calculate_ionospheric_loss(0.1458, 90.0, 103.0, 2.0, DEFAULT_PHYSICS)
    same_band = calculate_ionospheric_loss(0.1458, 90.0, 103.0, 2.3, DEFAULT_PHYSICS)
    next_band = calculate_ionospheric_loss(0.1458, 90.0, 103.0, 3.0, DEFAULT_PHYSICS)

    assert same_band == pytest.approx(lower_band)
    assert next_band > same_band


def test_rain_and_gas_are_zero_below_configured_validity_band() -> None:
    rain, gas = calculate_atmospheric_components(
        13.7,
        100.7,
        0.1458,
        10.0,
        50.0,
        90.0,
        DEFAULT_PHYSICS,
    )

    assert rain == 0.0
    assert gas == 0.0


def test_ionospheric_inputs_remain_finite_at_low_elevation() -> None:
    for frequency in (0.1458, 8.212):
        for elevation in (0.1, 1.0, 5.0, 90.0):
            value = calculate_ionospheric_loss(frequency, elevation, 200.0, 9.0, DEFAULT_PHYSICS)
            assert math.isfinite(value)
