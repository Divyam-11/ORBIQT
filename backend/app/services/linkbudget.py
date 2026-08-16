"""Deterministic RF link budget and SNR-to-throughput bridge."""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Any

from ..config import LinkBudgetConfig, Settings


MODCODS: tuple[tuple[str, float, float], ...] = (
    ("outage", -999.0, 0.0),
    ("BPSK-1/2", 3.0, 0.5),
    ("QPSK-1/2", 6.0, 1.0),
    ("QPSK-3/4", 9.0, 1.5),
    ("8PSK-2/3", 12.0, 2.0),
    ("16APSK-3/4", 16.0, 3.0),
    ("32APSK-4/5", 21.0, 4.0),
)


@dataclass(frozen=True)
class LinkBudgetResult:
    slant_range_km: float
    elevation_deg: float
    fspl_db: float
    atmospheric_loss_db: float
    cn0_dbhz: float
    snr_db: float | None
    rain_attenuation_db: float
    modcod: str
    spectral_efficiency: float
    bitrate_bps: float

    def to_dict(self) -> dict[str, Any]:
        return {
            "slant_range_km": self.slant_range_km,
            "elevation_deg": self.elevation_deg,
            "fspl_db": self.fspl_db,
            "atmospheric_loss_db": self.atmospheric_loss_db,
            "cn0_dbhz": self.cn0_dbhz,
            "snr_db": self.snr_db,
            "rain_attenuation_db": self.rain_attenuation_db,
            "modcod": self.modcod,
            "spectral_efficiency": self.spectral_efficiency,
            "bitrate_bps": self.bitrate_bps,
        }


def calculate_fspl(slant_range_km: float, freq_ghz: float) -> float:
    if slant_range_km <= 0 or freq_ghz <= 0:
        return 0.0
    return 20.0 * math.log10(slant_range_km) + 20.0 * math.log10(freq_ghz) + 92.45


def calculate_atmospheric_attenuation(
    lat: float,
    lon: float,
    freq_ghz: float,
    elevation_angle: float,
    rain_rate: float,
    humidity: float,
) -> float:
    """A visible, bounded ITU-inspired rain/gas approximation.

    ``lat`` and ``lon`` are retained in the signature for compatibility and
    future ITU-R P.839 effective-height improvements.
    """

    del lon
    if elevation_angle <= 0:
        return 0.0
    elevation = max(0.1, float(elevation_angle))
    frequency_factor = max(0.25, min(3.0, float(freq_ghz) / 12.0))
    # Effective rain height is latitude-dependent; this simple interpolation is
    # stable for the capstone's station-scale calculations.
    rain_height_km = max(2.0, 5.0 - abs(float(lat)) / 60.0 * 2.0)
    slant_factor = min(12.0, rain_height_km / math.sin(math.radians(elevation)))
    gamma_r = 0.0188 * max(0.0, float(rain_rate)) ** 1.15 * frequency_factor
    rain_loss = gamma_r * slant_factor
    gas_loss = 0.5 * max(0.0, min(100.0, float(humidity))) / 100.0 / math.sin(math.radians(elevation))
    return max(0.0, rain_loss + gas_loss)


def calculate_snr(fspl: float, l_atm: float, config: LinkBudgetConfig, bandwidth_hz: float = 36e6) -> float:
    cn0_dbhz = config.eirp_dbw + config.g_t_dbk - fspl - l_atm + 228.6
    return cn0_dbhz - 10.0 * math.log10(max(1.0, bandwidth_hz))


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
) -> LinkBudgetResult:
    settings = settings or Settings()
    if elevation_deg <= 0 or slant_range_km <= 0:
        return LinkBudgetResult(
            slant_range_km=float(slant_range_km),
            elevation_deg=float(elevation_deg),
            fspl_db=0.0,
            atmospheric_loss_db=0.0,
            cn0_dbhz=0.0,
            snr_db=None,
            rain_attenuation_db=0.0,
            modcod="outage",
            spectral_efficiency=0.0,
            bitrate_bps=0.0,
        )
    fspl = calculate_fspl(slant_range_km, config.freq_ghz)
    atmospheric = calculate_atmospheric_attenuation(
        config.lat, config.lon, config.freq_ghz, elevation_deg, rain_rate_mmh, humidity
    )
    cn0 = config.eirp_dbw + config.g_t_dbk - fspl - atmospheric + 228.6
    snr = cn0 - 10.0 * math.log10(settings.bandwidth_hz)
    modcod, efficiency = select_modcod(snr)
    bitrate = settings.symbol_rate * efficiency
    rain_only = max(0.0, atmospheric - 0.5 * max(0.0, min(100.0, humidity)) / 100.0 / math.sin(math.radians(max(0.1, elevation_deg))))
    return LinkBudgetResult(
        slant_range_km=float(slant_range_km),
        elevation_deg=float(elevation_deg),
        fspl_db=fspl,
        atmospheric_loss_db=atmospheric,
        cn0_dbhz=cn0,
        snr_db=snr,
        rain_attenuation_db=rain_only,
        modcod=modcod,
        spectral_efficiency=efficiency,
        bitrate_bps=bitrate,
    )


def capacity_from_profile(
    samples: list[dict[str, Any]],
    config: LinkBudgetConfig,
    settings: Settings | None = None,
    weather_by_timestamp: dict[str, dict[str, float]] | None = None,
) -> tuple[int, list[dict[str, Any]]]:
    """Integrate supportable bitrate over a contact profile."""

    settings = settings or Settings()
    weather_by_timestamp = weather_by_timestamp or {}
    total_bits = 0.0
    enriched: list[dict[str, Any]] = []
    for index, sample in enumerate(samples):
        timestamp = str(sample.get("timestamp"))
        weather = weather_by_timestamp.get(timestamp, {})
        rain = float(weather.get("rain_rate_mmh", sample.get("rain_rate_mmh", 0.0)))
        humidity = float(weather.get("humidity", sample.get("humidity", 50.0)))
        result = link_budget(
            float(sample.get("slant_range_km", 0.0)),
            float(sample.get("elevation_deg", 0.0)),
            config,
            rain,
            humidity,
            settings,
        )
        if result.bitrate_bps > 0:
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

