"""Single source of truth for residual-model features."""

from __future__ import annotations

from datetime import datetime
from typing import Any


FEATURE_NAMES = [
    "elevation_deg",
    "azimuth_deg",
    "slant_range_km",
    "range_rate_km_s",
    "tle_age_hours",
    "frequency_hz",
    "station_id",
    "station_lat",
    "station_lon",
    "local_hour",
    "day_of_year",
    "rain_rate_mm_h",
    "cloud_cover",
    "humidity",
    "temperature",
    "predicted_snr_db",
]

# D1 segment-model contract.  The legacy per-sample names above remain for
# existing notebooks and API diagnostics; new training uses this explicit
# schema rather than silently changing the old feature list.
SEGMENT_FEATURE_NAMES = [
    "elevation_deg_median",
    "azimuth_deg_median",
    "slant_range_km_median",
    "range_rate_km_s_median",
    "is_ascending",
    "pass_max_elevation_deg",
    "tle_age_hours",
    "frequency_hz",
    "transmitter_type",
    "bandwidth_hz",
    "precip_mm_h",
    "cloud_cover_pct",
    "relative_humidity_pct",
    "temperature_c",
    "wind_speed_m_s",
    "integrated_water_vapour",
    "station_lat",
    "station_lon",
    "station_alt_m",
    "station_baseline_offset_db",
    "station_obs_count",
    "local_hour",
    "day_of_year",
    "predicted_snr_db",
    "satellite_norad",
]


def build_features(
    geometry: dict[str, Any],
    station: dict[str, Any],
    weather: dict[str, Any],
    predicted_snr_db: float,
    timestamp: datetime,
    tle_age_hours: float,
) -> dict[str, Any]:
    return {
        "elevation_deg": float(geometry.get("elevation_deg", 0.0)),
        "azimuth_deg": float(geometry.get("azimuth_deg", 0.0)),
        "slant_range_km": float(geometry.get("slant_range_km", 0.0)),
        "range_rate_km_s": float(geometry.get("range_rate_km_s", 0.0)),
        "tle_age_hours": float(tle_age_hours),
        "frequency_hz": float(geometry.get("frequency_hz", 0.0)),
        "station_id": str(station.get("id", "")),
        "station_lat": float(station.get("lat", 0.0)),
        "station_lon": float(station.get("lon", 0.0)),
        "local_hour": timestamp.hour,
        "day_of_year": timestamp.timetuple().tm_yday,
        "rain_rate_mm_h": float(weather.get("rain_rate_mmh", 0.0)),
        "cloud_cover": float(weather.get("cloud_cover", 0.0)),
        "humidity": float(weather.get("humidity", 50.0)),
        "temperature": float(weather.get("temperature", 25.0)),
        "predicted_snr_db": float(predicted_snr_db),
    }
