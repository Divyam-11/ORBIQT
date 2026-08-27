"""Canonical link-budget physics shared by dataset generation and serving."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

import numpy as np


EARTH_RADIUS_KM = 6371.0

# Cafolla et al. (2025) fit daily maximum global TEC as
# A/2 * [1 + tanh((F10.7 - x0) / w)].  The four seasonal parameter sets are
# averaged here to give this small, deterministic generator/serving proxy;
# the configured VTEC scale then converts that global maximum into an explicit
# local-path estimate.  Source: https://doi.org/10.1029/2025SW004745
_TEC_F107_PARAMETERS = (112.175, 82.3, 48.25)


@dataclass(frozen=True)
class PhysicsParameters:
    rain_k: float = 0.0188
    rain_alpha: float = 1.15
    gas_coefficient: float = 0.5
    rain_reference_freq_ghz: float = 12.0
    # The rain/gas approximation is not extrapolated below 1 GHz.  At VHF the
    # propagation term is instead carried by the ionosphere model below.
    rain_model_min_freq_ghz: float = 1.0
    rain_height_base_km: float = 5.0
    rain_height_latitude_factor_km: float = 0.015
    gas_frequency_exponent: float = 0.5
    # The effective magnetic field is the path-averaged line-of-sight
    # component used by the Faraday proxy, not the total geomagnetic field.
    ionosphere_vtec_scale: float = 0.2
    ionosphere_shell_height_km: float = 350.0
    ionosphere_effective_magnetic_field_t: float = 2.0e-6
    ionosphere_max_polarization_loss_db: float = 20.0
    ionosphere_scintillation_reference_freq_ghz: float = 1.0
    ionosphere_kp_allowances_db: tuple[float, float, float, float] = (0.0, 0.5, 1.5, 3.0)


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
    # This simple rain/gas approximation is calibrated for microwave links;
    # do not let its fractional frequency scaling manufacture VHF absorption.
    if freq_ghz < float(getattr(physics, "rain_model_min_freq_ghz", 1.0)):
        return 0.0, 0.0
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


def _tec_from_f107(f107_flux: float, physics: Any) -> float:
    """Return the configured local VTEC proxy in TECU.

    The cited Cafolla et al. fit is for daily global maximum TEC.  ORBIQT
    uses its published tanh relationship and an explicit configured scale to
    obtain a conservative local-path proxy; the scale is deliberately
    surfaced in ``PhysicsParameters`` rather than hidden in this function.
    """

    amplitude, midpoint, width = _TEC_F107_PARAMETERS
    daily_max_tecu = amplitude / 2.0 * (1.0 + np.tanh((float(f107_flux) - midpoint) / width))
    return max(1.0, float(daily_max_tecu) * float(getattr(physics, "ionosphere_vtec_scale", 0.2)))


def _kp_scintillation_allowance(k_index: float, freq_ghz: float, physics: Any) -> float:
    """Return a non-interpolated, frequency-scaled Kp allowance in dB.

    Kp is a banded three-hour index, so the allowance intentionally uses
    step-wise bands.  The frequency roll-off is an engineering allowance for
    the well-known reduction in scintillation impact at microwave frequency;
    it makes the allowance negligible on the SDGSAT-1 X-band link.
    """

    allowances = tuple(float(value) for value in getattr(physics, "ionosphere_kp_allowances_db", (0.0, 0.5, 1.5, 3.0)))
    if len(allowances) != 4:
        raise ValueError("ionosphere_kp_allowances_db must contain four values")
    if k_index < 3.0:
        base_allowance = allowances[0]
    elif k_index < 5.0:
        base_allowance = allowances[1]
    elif k_index < 7.0:
        base_allowance = allowances[2]
    else:
        base_allowance = allowances[3]
    reference_frequency = max(float(getattr(physics, "ionosphere_scintillation_reference_freq_ghz", 1.0)), 1e-9)
    frequency_scale = min(1.0, (reference_frequency / float(freq_ghz)) ** 2)
    return max(0.0, base_allowance) * frequency_scale


def calculate_ionospheric_loss(
    freq_ghz: float,
    elevation_angle: float,
    f107_flux: float,
    k_index: float,
    physics: Any = DEFAULT_PHYSICS,
) -> float:
    """Estimate ionospheric loss in dB for the configured link.

    The Faraday-rotation portion follows ITU-R P.531-11, eq. (1):
    ``theta = 2.36e-14 * B_av * N_T / f_GHz**2`` for ``B_av`` in tesla and
    ``N_T`` in electrons/m².  Slant TEC uses the thin-shell obliquity factor.
    Polarization mismatch is approximated by ``-20 log10(|cos(theta)|)`` and
    capped; the Kp term is a separate step-wise scintillation allowance.

    TEC is driven by the published Cafolla et al. (2025) F10.7 tanh fit
    (doi:10.1029/2025SW004745).  That paper predicts daily global maximum TEC,
    so the configured VTEC scale is an explicit local-path assumption, not a
    claim that the model replaces a site-specific ionosonde/GNSS TEC feed.
    ITU source: https://www.itu.int/dms_pubrec/itu-r/rec/p/R-REC-P.531-11-201202-S!!PDF-E.pdf
    """

    frequency = float(freq_ghz)
    elevation = float(elevation_angle)
    solar_flux = float(f107_flux)
    kp = float(k_index)
    if not all(np.isfinite(value) for value in (frequency, elevation, solar_flux, kp)):
        raise ValueError("Ionospheric inputs must be finite")
    if frequency <= 0:
        raise ValueError("Frequency must be positive")
    if solar_flux < 0 or kp < 0:
        raise ValueError("F10.7 and Kp must not be negative")

    elevation = max(elevation, 0.1)
    shell_height = float(getattr(physics, "ionosphere_shell_height_km", 350.0))
    if shell_height <= 0:
        raise ValueError("Ionosphere shell height must be positive")
    sine_term = EARTH_RADIUS_KM * np.cos(np.radians(elevation)) / (EARTH_RADIUS_KM + shell_height)
    obliquity = 1.0 / np.sqrt(max(1e-12, 1.0 - float(sine_term) ** 2))
    vtec_tecu = _tec_from_f107(solar_flux, physics)
    slant_tec = vtec_tecu * 1.0e16 * obliquity

    effective_field = max(0.0, float(getattr(physics, "ionosphere_effective_magnetic_field_t", 2.0e-6)))
    rotation_rad = 2.36e-14 * effective_field * slant_tec / frequency**2
    max_polarization_loss = max(0.0, float(getattr(physics, "ionosphere_max_polarization_loss_db", 20.0)))
    if max_polarization_loss == 0.0:
        polarization_loss = 0.0
    else:
        # Capping theta before taking cos makes the reported loss monotone up
        # to the documented cap instead of re-introducing the periodic
        # ambiguity of a full Faraday phase wrap.
        minimum_cosine = 10.0 ** (-max_polarization_loss / 20.0)
        theta_limit = float(np.arccos(minimum_cosine))
        bounded_rotation = min(abs(rotation_rad), theta_limit)
        polarization_loss = -20.0 * np.log10(max(float(np.cos(bounded_rotation)), minimum_cosine))

    scintillation_loss = _kp_scintillation_allowance(kp, frequency, physics)
    total = polarization_loss + scintillation_loss
    return float(total if np.isfinite(total) else 0.0)


def calculate_snr(fspl: float, l_atm: float, config: Any, bandwidth_hz: float | None = None) -> float:
    """Compute the deterministic link-budget SNR estimate in dB."""

    bandwidth = float(bandwidth_hz if bandwidth_hz is not None else getattr(config, "bandwidth_hz", 0.0))
    if bandwidth <= 0:
        raise ValueError("Bandwidth must be positive")
    bandwidth_db = 10.0 * np.log10(bandwidth)
    polarization_loss = max(0.0, float(getattr(config, "polarization_loss_db", 0.0) or 0.0))
    return float(config.eirp_dbw - fspl - l_atm + config.g_t_dbk + 228.6 - bandwidth_db - polarization_loss)
