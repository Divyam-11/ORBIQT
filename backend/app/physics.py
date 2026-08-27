"""Canonical link-budget physics shared by dataset generation and serving."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

import numpy as np


@dataclass(frozen=True)
class PhysicsParameters:
    rain_k: float = 0.0188
    rain_alpha: float = 1.15
    gas_coefficient: float = 0.5
    rain_reference_freq_ghz: float = 12.0
    rain_height_base_km: float = 5.0
    rain_height_latitude_factor_km: float = 0.015
    gas_frequency_exponent: float = 0.5


DEFAULT_PHYSICS = PhysicsParameters()


def calculate_fspl(slant_range_km: float | np.ndarray, freq_ghz: float) -> float | np.ndarray:
    """Free-space path loss in dB for kilometres and GHz."""

    if freq_ghz <= 0:
        raise ValueError("Frequency must be positive")
    distance = np.maximum(np.asarray(slant_range_km, dtype=float), 1e-9)
    result = 20 * np.log10(distance) + 20 * np.log10(freq_ghz) + 92.45
    return float(result) if result.ndim == 0 else result


def rain_height_km(latitude_deg: float, physics: Any = DEFAULT_PHYSICS) -> float:
    return max(1.0, float(physics.rain_height_base_km) - float(physics.rain_height_latitude_factor_km) * abs(float(latitude_deg)))


def calculate_atmospheric_components(
    lat: float,
    lon: float,
    freq_ghz: float,
    elevation_angle: float,
    rain_rate: float,
    humidity: float,
    physics: Any = DEFAULT_PHYSICS,
) -> tuple[float, float]:
    """Return frequency-aware rain and gaseous attenuation in dB."""

    del lon
    if freq_ghz <= 0:
        raise ValueError("Frequency must be positive")
    elevation = max(float(elevation_angle), 0.1)
    sin_elevation = max(float(np.sin(np.radians(elevation))), 1e-6)
    frequency_ratio = float(freq_ghz) / float(physics.rain_reference_freq_ghz)
    rain_frequency_scale = frequency_ratio**2
    rain_specific = float(physics.rain_k) * max(float(rain_rate), 0.0) ** float(physics.rain_alpha) * rain_frequency_scale
    rain_path_km = rain_height_km(lat, physics) / sin_elevation
    rain_loss = rain_specific * rain_path_km
    gas_loss = (
        float(physics.gas_coefficient)
        * max(frequency_ratio, 1e-9) ** float(physics.gas_frequency_exponent)
        * max(float(humidity), 0.0)
        / 100.0
        / sin_elevation
    )
    return float(rain_loss), float(gas_loss)


def calculate_atmospheric_attenuation(
    lat: float,
    lon: float,
    freq_ghz: float,
    elevation_angle: float,
    rain_rate: float,
    humidity: float,
    physics: Any = DEFAULT_PHYSICS,
) -> float:
    rain_loss, gas_loss = calculate_atmospheric_components(
        lat, lon, freq_ghz, elevation_angle, rain_rate, humidity, physics
    )
    return rain_loss + gas_loss


def calculate_snr(fspl: float, l_atm: float, config: Any, bandwidth_hz: float | None = None) -> float:
    """Compute the deterministic link-budget SNR estimate in dB."""

    bandwidth = float(bandwidth_hz if bandwidth_hz is not None else getattr(config, "bandwidth_hz", 0.0))
    if bandwidth <= 0:
        raise ValueError("Bandwidth must be positive")
    bandwidth_db = 10.0 * np.log10(bandwidth)
    polarization_loss = max(0.0, float(getattr(config, "polarization_loss_db", 0.0) or 0.0))
    return float(config.eirp_dbw - fspl - l_atm + config.g_t_dbk + 228.6 - bandwidth_db - polarization_loss)
