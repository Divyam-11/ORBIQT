"""Deterministic RF link budget backed by the canonical physics module."""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Any

from ..config import LinkBudgetConfig, Settings
from ..physics import (
    DEFAULT_PHYSICS,
    calculate_atmospheric_attenuation as _canonical_atmospheric_attenuation,
    calculate_atmospheric_components as _canonical_atmospheric_components,
    calculate_fspl as _canonical_fspl,
    calculate_ionospheric_loss as _canonical_ionospheric_loss,
    calculate_snr as _canonical_snr,
)


MODCODS: tuple[tuple[str, float, float], ...] = (
    ("outage", -999.0, 0.0),
    ("BPSK-1/2", 3.0, 0.5),
    ("QPSK-1/2", 6.0, 1.0),
    ("QPSK-3/4", 9.0, 1.5),
    ("8PSK-2/3", 12.0, 2.0),
    ("16APSK-3/4", 16.0, 3.0),
    ("32APSK-4/5", 21.0, 4.0),
)

# This is the serving threshold used for the declared SDGSAT-1 mode.  It is
# deliberately kept separate from the generic MODCOD ladder: the satellite's
# 8PSK + rate-7/8 LDPC mode is fixed and must not be relabelled as whichever
# generic mode happens to clear the current SNR.
FIXED_SCHEME_THRESHOLDS_DB: dict[tuple[str, str], float] = {
    ("8PSK", "LDPC-7/8"): 12.0,
}


@dataclass(frozen=True)
class LinkBudgetResult:
    slant_range_km: float
    elevation_deg: float
    fspl_db: float
    atmospheric_loss_db: float
    cn0_dbhz: float
    snr_db: float | None
    rain_attenuation_db: float
    gas_attenuation_db: float
    ionospheric_loss_db: float
    modcod: str
    spectral_efficiency: float | None
    bitrate_bps: float | None
    bandwidth_hz: float
    link_margin_db: float | None
    modulation: str | None
    coding: str | None

    def to_dict(self) -> dict[str, Any]:
        return {
            "slant_range_km": self.slant_range_km,
            "elevation_deg": self.elevation_deg,
            "fspl_db": self.fspl_db,
            "atmospheric_loss_db": self.atmospheric_loss_db,
            "cn0_dbhz": self.cn0_dbhz,
            "snr_db": self.snr_db,
            "rain_attenuation_db": self.rain_attenuation_db,
            "gas_attenuation_db": self.gas_attenuation_db,
            "ionospheric_loss_db": self.ionospheric_loss_db,
            "modcod": self.modcod,
            "spectral_efficiency": self.spectral_efficiency,
            "bitrate_bps": self.bitrate_bps,
            "bandwidth_hz": self.bandwidth_hz,
            "link_margin_db": self.link_margin_db,
            "modulation": self.modulation,
            "coding": self.coding,
        }


def calculate_fspl(slant_range_km: float, freq_ghz: float) -> float:
    if slant_range_km <= 0:
        return 0.0
    return float(_canonical_fspl(slant_range_km, freq_ghz))


def calculate_atmospheric_attenuation(
    lat: float,
    lon: float,
    freq_ghz: float,
    elevation_angle: float,
    rain_rate: float,
    humidity: float,
) -> float:
    return float(_canonical_atmospheric_attenuation(lat, lon, freq_ghz, elevation_angle, rain_rate, humidity, DEFAULT_PHYSICS))


def calculate_snr(fspl: float, l_atm: float, config: LinkBudgetConfig, bandwidth_hz: float | None = None) -> float:
    return float(_canonical_snr(fspl, l_atm, config, bandwidth_hz))


def select_modcod(snr_db: float) -> tuple[str, float]:
    selected = MODCODS[0]
    for candidate in MODCODS:
        if snr_db >= candidate[1]:
            selected = candidate
    return selected[0], selected[2]


def link_budget(
    slant_range_km: float,
    elevation_deg: float,
    config: LinkBudgetConfig,
    rain_rate_mmh: float = 0.0,
    humidity: float = 50.0,
    settings: Settings | None = None,
    f107_flux: float | None = None,
    k_index: float | None = None,
    physics: Any | None = None,
) -> LinkBudgetResult:
    settings = settings or Settings()
    physics = physics or DEFAULT_PHYSICS
    configured_bandwidth = getattr(config, "bandwidth_hz", None)
    bandwidth = float(configured_bandwidth if configured_bandwidth is not None else settings.bandwidth_hz)
    if bandwidth <= 0:
        raise ValueError("Bandwidth must be positive")
    modulation = getattr(config, "modulation", None) or None
    coding = getattr(config, "coding", None) or None
    analog_voice = bool(getattr(config, "analog_voice", False))
    declared_mode = " + ".join(part for part in (modulation, coding) if part)

    def empty_result() -> LinkBudgetResult:
        return LinkBudgetResult(
            slant_range_km=float(slant_range_km),
            elevation_deg=float(elevation_deg),
            fspl_db=0.0,
            atmospheric_loss_db=0.0,
            cn0_dbhz=0.0,
            snr_db=None,
            rain_attenuation_db=0.0,
            gas_attenuation_db=0.0,
            ionospheric_loss_db=0.0,
            modcod="FM-voice" if analog_voice else (declared_mode or "outage"),
            spectral_efficiency=None if analog_voice else (0.0 if not declared_mode else None),
            bitrate_bps=None if analog_voice else 0.0,
            bandwidth_hz=bandwidth,
            link_margin_db=None,
            modulation=modulation,
            coding=coding,
        )

    if elevation_deg <= 0 or slant_range_km <= 0:
        return empty_result()

    fspl = calculate_fspl(slant_range_km, config.freq_ghz)
    rain_loss, gas_loss = _canonical_atmospheric_components(
        config.lat,
        config.lon,
        config.freq_ghz,
        elevation_deg,
        rain_rate_mmh,
        humidity,
        physics,
    )
    ionospheric_loss = _canonical_ionospheric_loss(
        config.freq_ghz,
        elevation_deg,
        float(settings.nominal_f107_flux if f107_flux is None else f107_flux),
        float(settings.nominal_k_index if k_index is None else k_index),
        physics,
    )
    atmospheric = rain_loss + gas_loss + ionospheric_loss
    snr = calculate_snr(fspl, atmospheric, config, bandwidth)
    cn0 = snr + 10.0 * math.log10(bandwidth)
    link_margin: float | None = None
    if analog_voice:
        modcod = "FM-voice"
        efficiency = None
        bitrate = None
    elif modulation or coding:
        modcod = declared_mode
        if modulation == "8PSK" and coding == "LDPC-7/8":
            efficiency = 3.0 * (7.0 / 8.0)
            required_snr = FIXED_SCHEME_THRESHOLDS_DB[(modulation, coding)]
            link_margin = float(snr - required_snr)
            bitrate = float(bandwidth * efficiency) if link_margin >= 0 else 0.0
        else:
            # Keep unknown declared modes explicit instead of selecting a
            # misleading generic MODCOD.  A future catalog entry can add its
            # own scheme threshold and spectral efficiency.
            efficiency = None
            bitrate = 0.0
    else:
        modcod, efficiency = select_modcod(snr)
        bitrate = float(settings.symbol_rate * efficiency)
    return LinkBudgetResult(
        slant_range_km=float(slant_range_km),
        elevation_deg=float(elevation_deg),
        fspl_db=fspl,
        atmospheric_loss_db=float(atmospheric),
        cn0_dbhz=float(cn0),
        snr_db=float(snr),
        rain_attenuation_db=float(rain_loss),
        gas_attenuation_db=float(gas_loss),
        ionospheric_loss_db=float(ionospheric_loss),
        modcod=modcod,
        spectral_efficiency=efficiency,
        bitrate_bps=bitrate,
        bandwidth_hz=bandwidth,
        link_margin_db=link_margin,
        modulation=modulation,
        coding=coding,
    )


def capacity_from_profile(
    samples: list[dict[str, Any]],
    config: LinkBudgetConfig,
    settings: Settings | None = None,
    weather_by_timestamp: dict[str, dict[str, float]] | None = None,
) -> tuple[int, list[dict[str, Any]]]:
    """Integrate supportable bitrate over a physical contact profile."""

    settings = settings or Settings()
    weather_by_timestamp = weather_by_timestamp or {}
    total_bits = 0.0
    enriched: list[dict[str, Any]] = []
    for index, sample in enumerate(samples):
        timestamp = str(sample.get("timestamp"))
        weather = weather_by_timestamp.get(timestamp, {})
        rain = float(weather.get("rain_rate_mmh", sample.get("rain_rate_mmh", 0.0)))
        humidity = float(weather.get("humidity", sample.get("humidity", 50.0)))
        f107_flux = float(weather.get("f107_flux", sample.get("f107_flux", settings.nominal_f107_flux)))
        k_index = float(weather.get("k_index", sample.get("k_index", settings.nominal_k_index)))
        result = link_budget(
            float(sample.get("slant_range_km", 0.0)),
            float(sample.get("elevation_deg", 0.0)),
            config,
            rain,
            humidity,
            settings,
            f107_flux,
            k_index,
        )
        if result.bitrate_bps is not None and result.bitrate_bps > 0:
            if index + 1 < len(samples):
                next_timestamp = samples[index + 1].get("timestamp")
                try:
                    from ..utils import parse_datetime

                    duration = max(1.0, (parse_datetime(str(next_timestamp)) - parse_datetime(timestamp)).total_seconds())
                except (TypeError, ValueError):
                    duration = float(settings.contact_sample_seconds)
            else:
                duration = float(settings.contact_sample_seconds)
            total_bits += result.bitrate_bps * duration
        enriched.append({**sample, **result.to_dict()})
    usable = max(0.0, 1.0 - settings.protocol_overhead_frac) * max(0.0, 1.0 - settings.retransmission_allowance_frac)
    acquisition_bits = settings.acquisition_delay_s * settings.symbol_rate
    total_bits = max(0.0, total_bits - acquisition_bits) * usable
    return int(total_bits / 8.0), enriched
