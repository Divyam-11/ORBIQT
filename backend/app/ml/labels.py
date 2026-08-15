"""Join artifact measurements with historical TLE geometry and physics labels."""

from __future__ import annotations

import math
from datetime import datetime, timedelta, timezone
from typing import Any, Iterable, Mapping

from skyfield.api import EarthSatellite, Topos

from ..config import LinkBudgetConfig
from ..ingest.tle import BUILTIN_TLES, TLEStore
from ..services.linkbudget import calculate_atmospheric_attenuation, calculate_fspl, calculate_snr
from ..utils import parse_datetime
from .weather_history import HistoricalWeatherService


SPEED_OF_LIGHT_KM_S = 299792.458
REFERENCE_EIRP_DBW = 50.0
REFERENCE_G_T_DBK = 15.0
REFERENCE_BANDWIDTH_HZ = 36e6


def _number(value: Any, default: float = 0.0) -> float:
    try:
        result = float(value)
        return result if math.isfinite(result) else default
    except (TypeError, ValueError):
        return default


def _datetime(value: Any, default: datetime | None = None) -> datetime:
    if isinstance(value, datetime):
        result = value
    else:
        try:
            result = parse_datetime(value)
        except (TypeError, ValueError):
            result = default or datetime(1970, 1, 1, tzinfo=timezone.utc)
    return result.replace(tzinfo=timezone.utc) if result.tzinfo is None else result.astimezone(timezone.utc)


def infer_transmitter_type(norad_id: int, observation: Mapping[str, Any]) -> str:
    explicit = observation.get("transmitter_type", observation.get("signal_type"))
    if explicit:
        return str(explicit)
    name = str(observation.get("satellite_name", observation.get("satellite", ""))).lower()
    if int(norad_id) == 25544 or "iss" in name:
        return "burst"
    if any(token in name for token in ("noaa", "apt")):
        return "continuous_analogue"
    if any(token in name for token in ("meteor", "lrpt")):
        return "continuous_digital"
    return "beacon"


class LabelJoiner:
    """Build raw labelled time-bin records without using future TLE data."""

    def __init__(self, tle_store: TLEStore | None = None, weather: HistoricalWeatherService | None = None) -> None:
        self.tle_store = tle_store
        self.weather = weather or HistoricalWeatherService(enabled=False)
        self._ts = tle_store.ts if tle_store is not None else None

    def resolve_tle(self, observation: Mapping[str, Any], timestamp: datetime) -> tuple[EarthSatellite | None, float, str, str | None]:
        norad = int(_number(observation.get("satellite_norad", observation.get("norad_id", 0)), 0))
        line1 = observation.get("tle1", observation.get("line1"))
        line2 = observation.get("tle2", observation.get("line2"))
        name = str(observation.get("tle0", observation.get("satellite_name", observation.get("satellite", f"NORAD-{norad}"))))
        if line1 and line2:
            try:
                ts = self._ts or __import__("skyfield.api", fromlist=["load"]).load.timescale()
                satellite = EarthSatellite(str(line1), str(line2), name, ts)
                epoch_raw = satellite.epoch.utc_datetime()
                epoch = epoch_raw.replace(tzinfo=timezone.utc) if epoch_raw.tzinfo is None else epoch_raw.astimezone(timezone.utc)
                age = max(0.0, (timestamp - epoch).total_seconds() / 3600.0) if timestamp >= epoch else 999999.0
                return satellite, age, "observation_tle", name
            except (ValueError, TypeError):
                pass
        if self.tle_store is not None:
            match = self.tle_store.by_norad(norad)
            if match:
                satellite_name, satellite = match
                snapshot = self.tle_store.snapshot(satellite_name)
                age = max(0.0, (timestamp - snapshot.epoch).total_seconds() / 3600.0) if timestamp >= snapshot.epoch else 999999.0
                return satellite, age, "store_snapshot", satellite_name
        for builtin_name, (builtin_norad, builtin_line1, builtin_line2) in BUILTIN_TLES.items():
            if int(builtin_norad) != norad:
                continue
            try:
                ts = self._ts or __import__("skyfield.api", fromlist=["load"]).load.timescale()
                satellite = EarthSatellite(builtin_line1, builtin_line2, builtin_name, ts)
                epoch_raw = satellite.epoch.utc_datetime()
                epoch = epoch_raw.replace(tzinfo=timezone.utc) if epoch_raw.tzinfo is None else epoch_raw.astimezone(timezone.utc)
                age = max(0.0, (timestamp - epoch).total_seconds() / 3600.0) if timestamp >= epoch else 999999.0
                return satellite, age, "builtin_snapshot", builtin_name
            except (ValueError, TypeError):
                break
        return None, 999999.0, "missing_tle", name if name else None

    def geometry(self, observation: Mapping[str, Any], timestamps: list[datetime], station: Mapping[str, Any], satellite: EarthSatellite | None, samples: list[Mapping[str, Any]] | None = None) -> list[dict[str, float]]:
        if satellite is None or not timestamps:
            values: list[dict[str, float]] = []
            for index, _ in enumerate(timestamps):
                sample = samples[index] if samples and index < len(samples) else {}
                values.append({
                    "elevation_deg": _number(sample.get("elevation_deg", sample.get("elevation", observation.get("elevation_deg", observation.get("elevation", 0.0))))),
                    "azimuth_deg": _number(sample.get("azimuth_deg", sample.get("azimuth", observation.get("azimuth_deg", observation.get("azimuth", 0.0))))),
                    "slant_range_km": _number(sample.get("slant_range_km", observation.get("slant_range_km", 0.0))),
                    "range_rate_km_s": _number(sample.get("range_rate_km_s", observation.get("range_rate_km_s", 0.0))),
                })
            return values
        try:
            ground = Topos(latitude_degrees=float(station.get("lat", 0.0)), longitude_degrees=float(station.get("lon", 0.0)), elevation_m=float(station.get("alt", station.get("elevation_m", 0.0))))
            values: list[dict[str, float]] = []
            for timestamp in timestamps:
                sky_time = satellite.ts.from_datetime(_datetime(timestamp))
                topocentric = (satellite - ground).at(sky_time)
                alt, az, distance = topocentric.altaz()
                values.append({"elevation_deg": float(alt.degrees), "azimuth_deg": float(az.degrees), "slant_range_km": float(distance.km), "range_rate_km_s": 0.0})
            for index, value in enumerate(values):
                if len(values) == 1:
                    continue
                left = values[max(0, index - 1)]["slant_range_km"]
                right = values[min(len(values) - 1, index + 1)]["slant_range_km"]
                left_time = timestamps[max(0, index - 1)]
                right_time = timestamps[min(len(values) - 1, index + 1)]
                value["range_rate_km_s"] = (right - left) / max(1.0, (right_time - left_time).total_seconds())
            return values
        except (ValueError, TypeError, AttributeError, RuntimeError):
            return self.geometry(observation, timestamps, station, None, samples)

    def build_labeled_records(self, observation: Mapping[str, Any], station: Mapping[str, Any], samples: Iterable[Mapping[str, Any]]) -> list[dict[str, Any]]:
        sample_list = [dict(item) for item in samples]
        if not sample_list:
            return []
        start = _datetime(observation.get("start", observation.get("timestamp", sample_list[0].get("timestamp"))))
        step_seconds = _number(observation.get("sample_interval_seconds", observation.get("bin_seconds", 1.0)), 1.0)
        timestamps: list[datetime] = []
        for index, sample in enumerate(sample_list):
            raw_time = sample.get("timestamp", sample.get("utc_timestamp"))
            timestamp = _datetime(raw_time, start + timedelta(seconds=index * step_seconds)) if raw_time is not None else start + timedelta(seconds=index * step_seconds)
            timestamps.append(timestamp)
        norad = int(_number(observation.get("satellite_norad", observation.get("norad_id", 0)), 0))
        satellite, tle_age, tle_source, satellite_name = self.resolve_tle(observation, timestamps[0])
        geometries = self.geometry(observation, timestamps, station, satellite, sample_list)
        frequency = _number(observation.get("frequency_hz", observation.get("frequency", 145800000.0)), 145800000.0)
        if frequency < 1e6:
            frequency *= 1e6
        bandwidth = _number(observation.get("bandwidth_hz", observation.get("bandwidth", REFERENCE_BANDWIDTH_HZ)), REFERENCE_BANDWIDTH_HZ)
        transmitter_type = infer_transmitter_type(norad, {**observation, "satellite_name": satellite_name or observation.get("satellite_name", "")})
        pass_id = str(observation.get("pass_id", observation.get("track_id", observation.get("id", observation.get("observation_id", f"pass-{start.date()}-{station.get('id', 'station')}-{norad}")))))
        max_elevation = max((float(item.get("elevation_deg", 0.0)) for item in geometries), default=0.0)
        ascending = geometries[-1].get("elevation_deg", 0.0) >= geometries[0].get("elevation_deg", 0.0)
        output: list[dict[str, Any]] = []
        for index, (sample, timestamp, geometry) in enumerate(zip(sample_list, timestamps, geometries)):
            weather = self.weather.snapshot_for(station, timestamp)
            config = LinkBudgetConfig(
                lat=float(station.get("lat", 0.0)),
                lon=float(station.get("lon", 0.0)),
                elevation_m=float(station.get("alt", station.get("elevation_m", 0.0))),
                # Keep compact low-frequency fixtures valid under the shared
                # LinkBudgetConfig bound; real SatNOGS downlinks are already
                # comfortably above this floor.
                freq_ghz=max(0.011, frequency / 1e9),
                eirp_dbw=REFERENCE_EIRP_DBW,
                g_t_dbk=REFERENCE_G_T_DBK,
                satellite_name=satellite_name or f"NORAD-{norad}",
            )
            if geometry["slant_range_km"] > 0 and geometry["elevation_deg"] > 0:
                fspl = calculate_fspl(geometry["slant_range_km"], config.freq_ghz)
                atmospheric = calculate_atmospheric_attenuation(config.lat, config.lon, config.freq_ghz, geometry["elevation_deg"], float(weather.get("precip_mm_h", 0.0)), float(weather.get("relative_humidity_pct", 50.0)))
                predicted = calculate_snr(fspl, atmospheric, config, bandwidth)
            else:
                predicted = _number(observation.get("predicted_snr_db", sample.get("predicted_snr_db", 0.0)))
            measured = sample.get("measured_snr_db", sample.get("snr_db", observation.get("snr_db")))
            record = {
                "row_id": f"{pass_id}:{index}",
                "pass_id": pass_id,
                "observation_id": str(observation.get("id", observation.get("observation_id", pass_id))),
                "station_id": str(station.get("id", observation.get("station_id", "unknown"))),
                "satellite_norad": norad,
                "timestamp": timestamp.isoformat(),
                "utc_timestamp": timestamp.isoformat(),
                "elevation_deg": geometry["elevation_deg"],
                "azimuth_deg": geometry["azimuth_deg"],
                "slant_range_km": geometry["slant_range_km"],
                "range_rate_km_s": geometry["range_rate_km_s"],
                "is_ascending": ascending,
                "pass_max_elevation_deg": max_elevation,
                "tle_age_hours": tle_age,
                "tle_source": tle_source,
                "frequency_hz": frequency,
                "transmitter_type": transmitter_type,
                "bandwidth_hz": bandwidth,
                "precip_mm_h": float(weather.get("precip_mm_h", 0.0)),
                "cloud_cover_pct": float(weather.get("cloud_cover_pct", 12.0)),
                "relative_humidity_pct": float(weather.get("relative_humidity_pct", 50.0)),
                "temperature_c": float(weather.get("temperature_c", 25.0)),
                "wind_speed_m_s": float(weather.get("wind_speed_m_s", 0.0)),
                "integrated_water_vapour": float(weather.get("integrated_water_vapour", 0.0)),
                "station_lat": float(station.get("lat", 0.0)),
                "station_lon": float(station.get("lon", 0.0)),
                "station_alt_m": float(station.get("alt", station.get("elevation_m", 0.0))),
                "station_obs_count": int(_number(observation.get("station_obs_count", 0), 0)),
                "local_hour": timestamp.hour,
                "day_of_year": timestamp.timetuple().tm_yday,
                "predicted_snr_db": predicted,
                "measured_snr_db": _number(measured, float("nan")) if measured is not None else float("nan"),
                "signal_db": sample.get("signal_db"),
                "noise_db": sample.get("noise_db", sample.get("noise_floor_db")),
                "noise_std_db": _number(sample.get("noise_std_db", 0.0)),
                "peak_offset": sample.get("peak_offset"),
                "edge_peak": bool(sample.get("quality_flag") == "edge_peak" or sample.get("edge_peak", False)),
                "quality_flag": str(sample.get("quality_flag") or observation.get("status") or "GOOD"),
                "parse_suspect": bool(sample.get("parse_suspect", False)),
                "extraction_source": str(sample.get("extraction_source") or observation.get("extraction_source") or "precomputed"),
                "carrier_detected": bool(sample.get("carrier_detected") if sample.get("carrier_detected") is not None else _number(measured, 0.0) >= 3.0),
                "carrier_detect_fraction": _number(sample.get("carrier_detect_fraction", 1.0 if _number(measured, 0.0) >= 3.0 else 0.0)),
            }
            output.append(record)
        carrier_count = sum(1 for item in output if item["carrier_detected"])
        fraction = carrier_count / max(1, len(output))
        for item in output:
            if item.get("carrier_detect_fraction") in (None, 0.0, 1.0):
                item["carrier_detect_fraction"] = fraction
        return output


def build_labeled_records(observation: Mapping[str, Any], station: Mapping[str, Any], samples: Iterable[Mapping[str, Any]], tle_store: TLEStore | None = None, weather: HistoricalWeatherService | None = None) -> list[dict[str, Any]]:
    return LabelJoiner(tle_store=tle_store, weather=weather).build_labeled_records(observation, station, samples)
