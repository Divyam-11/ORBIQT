"""Build configurable, multi-target historical link-budget datasets.

The generator intentionally keeps the physics estimate separate from the
observed label used by the ranker. TLEs, weather, and space weather are
cached as inputs; a failed TLE lookup is fatal, while degraded weather joins
are explicitly marked in the output and manifest.

Run from ``backend`` with::

    python data_pipeline.py --config config/dataset.yaml
"""

from __future__ import annotations

import argparse
import hashlib
import json
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta, timezone
from pathlib import Path
from typing import Any, Mapping, Sequence

import numpy as np
import pandas as pd
from skyfield.api import EarthSatellite, Topos, load

try:
    from app.ingest import catalog as _catalog
    from app.ingest import celestrak as _celestrak
    from app.ingest import environment as _environment
    from app.ingest import http as _http
except ModuleNotFoundError:  # pragma: no cover - repository-root imports
    from backend.app.ingest import catalog as _catalog
    from backend.app.ingest import celestrak as _celestrak
    from backend.app.ingest import environment as _environment
    from backend.app.ingest import http as _http

try:
    from app.ingest.catalog import (  # type: ignore[no-redef]
        DatasetConfig,
        GenerationConfig,
        NoiseConfig,
        PhysicsConfig,
        SatelliteConfig,
        SpaceWeatherConfig,
        StationConfig,
        WeatherFallbackConfig,
        load_dataset_config,
    )
    from app.ingest.celestrak import TLEFetchError, TLERecord, fetch_tle as _fetch_tle  # type: ignore[no-redef]
    from app.ingest.environment import (  # type: ignore[no-redef]
        fetch_historical_space_weather,
        get_historical_weather,
    )
except ImportError:  # pragma: no cover - repository-root imports
    from backend.app.ingest.catalog import (  # type: ignore[no-redef]
        DatasetConfig,
        GenerationConfig,
        NoiseConfig,
        PhysicsConfig,
        SatelliteConfig,
        SpaceWeatherConfig,
        StationConfig,
        WeatherFallbackConfig,
        load_dataset_config,
    )
    from backend.app.ingest.celestrak import TLEFetchError, TLERecord, fetch_tle as _fetch_tle  # type: ignore[no-redef]
    from backend.app.ingest.environment import (  # type: ignore[no-redef]
        fetch_historical_space_weather,
        get_historical_weather,
    )

try:
    from app.physics import (
        calculate_atmospheric_attenuation as _canonical_atmospheric_attenuation,
        calculate_atmospheric_components as _canonical_atmospheric_components,
        calculate_fspl as _canonical_fspl,
        calculate_snr as _canonical_snr,
        rain_height_km as _canonical_rain_height,
    )
except ModuleNotFoundError:  # pragma: no cover - repository-root imports
    from backend.app.physics import (
        calculate_atmospheric_attenuation as _canonical_atmospheric_attenuation,
        calculate_atmospheric_components as _canonical_atmospheric_components,
        calculate_fspl as _canonical_fspl,
        calculate_snr as _canonical_snr,
        rain_height_km as _canonical_rain_height,
    )


UTC = timezone.utc
MODULE_DIR = Path(__file__).resolve().parent
DEFAULT_CONFIG_PATH = _catalog.DEFAULT_CONFIG_PATH
DEFAULT_TIMEOUT_SECONDS = _http.DEFAULT_TIMEOUT_SECONDS

# Compatibility aliases keep the historical module usable as a library while
# the implementations live in app.ingest.  The dataset generator below and
# existing tests can therefore retain their original names.
_safe_name = _catalog._safe_name
_resolve_path = _catalog._resolve_path
_as_date = _catalog._as_date
_as_float = _catalog._as_float
_as_int = _catalog._as_int
_mapping = _catalog._mapping

_http_get = _http.http_get
_json_payload = _http.json_payload
_cache_json = _http.cache_json
_read_cached_json = _http.read_cached_json

_parse_tle_epoch = _celestrak._parse_tle_epoch
_parse_tle_text = _celestrak._parse_tle_text
_tle_epoch_token = _celestrak._tle_epoch_token
_cached_tles = _celestrak._cached_tles

_parse_datetime_utc = _environment._parse_datetime_utc
_naive_utc_timestamp = _environment._naive_utc_timestamp
_weather_cache_file = _environment._weather_cache_file
_weather_frame = _environment._weather_frame
_load_weather = _environment._load_weather
_payload_items = _environment._payload_items
_item_value = _environment._item_value
_parse_space_series = _environment._parse_space_series
_space_weather_cache_file = _environment._space_weather_cache_file
_load_space_weather = _environment._load_space_weather


def fetch_tle(
    norad_id: int,
    cache_dir: str | Path | None = None,
    *,
    force_refresh: bool = False,
    timeout: int = DEFAULT_TIMEOUT_SECONDS,
) -> TLERecord:
    """Compatibility wrapper that preserves monkeypatchable legacy HTTP hooks."""

    previous_hooks = {
        "http_get": _celestrak.http_get,
        "parse_tle_epoch": _celestrak._parse_tle_epoch,
        "parse_tle_text": _celestrak._parse_tle_text,
        "tle_epoch_token": _celestrak._tle_epoch_token,
        "cached_tles": _celestrak._cached_tles,
    }
    _celestrak.http_get = _http_get
    _celestrak._parse_tle_epoch = _parse_tle_epoch
    _celestrak._parse_tle_text = _parse_tle_text
    _celestrak._tle_epoch_token = _tle_epoch_token
    _celestrak._cached_tles = _cached_tles
    try:
        return _fetch_tle(norad_id, cache_dir, force_refresh=force_refresh, timeout=timeout)
    finally:
        _celestrak.http_get = previous_hooks["http_get"]
        _celestrak._parse_tle_epoch = previous_hooks["parse_tle_epoch"]
        _celestrak._parse_tle_text = previous_hooks["parse_tle_text"]
        _celestrak._tle_epoch_token = previous_hooks["tle_epoch_token"]
        _celestrak._cached_tles = previous_hooks["cached_tles"]


load_config = load_dataset_config


@dataclass(frozen=True)
class LinkBudgetConfig:
    """Per-link RF configuration retained for compatibility with callers."""

    lat: float
    lon: float
    elevation_m: float
    freq_ghz: float
    eirp_dbw: float
    g_t_dbk: float
    satellite_name: str
    bandwidth_hz: float
    polarization_loss_db: float = 0.0


DATASET_COLUMNS = [
    "pass_id",
    "timestamp",
    "satellite_name",
    "satellite_norad",
    "station_id",
    "station_lat",
    "station_lon",
    "station_elevation_m",
    "freq_ghz",
    "band",
    "bandwidth_hz",
    "eirp_dbw",
    "g_t_dbk",
    "tle_epoch",
    "tle_age_hours",
    "slant_range_km",
    "elevation_deg",
    "azimuth_deg",
    "rain_rate_mmh",
    "humidity",
    "cloud_cover",
    "weather_source",
    "f107_flux",
    "k_index",
    "space_weather_source",
    "fspl_db",
    "rain_attenuation_db",
    "gas_attenuation_db",
    "l_atm_db",
    "snr_db_physics",
    "scintillation_db",
    "pointing_loss_db",
    "station_offset_db",
    "snr_db",
]

def calculate_fspl(slant_range_km: float | np.ndarray, freq_ghz: float) -> float | np.ndarray:
    """Free-space path loss in dB for kilometres and GHz."""

    return _canonical_fspl(slant_range_km, freq_ghz)


def rain_height_km(latitude_deg: float, physics: PhysicsConfig | None = None) -> float:
    """Approximate the rain-layer height with a latitude-dependent profile."""

    return _canonical_rain_height(latitude_deg, physics or PhysicsConfig())


def calculate_atmospheric_components(
    lat: float,
    lon: float,
    freq_ghz: float,
    elevation_angle: float,
    rain_rate: float,
    humidity: float,
    physics: PhysicsConfig | None = None,
) -> tuple[float, float]:
    """Return rain and gaseous attenuation in dB.

    The configured rain coefficients are calibrated at the Ku-band reference
    frequency. A frequency roll-off makes the ISS VHF link effectively
    rain-insensitive while retaining meaningful Ku-band attenuation.
    """

    return _canonical_atmospheric_components(
        lat, lon, freq_ghz, elevation_angle, rain_rate, humidity, physics or PhysicsConfig()
    )


def calculate_atmospheric_attenuation(
    lat: float,
    lon: float,
    freq_ghz: float,
    elevation_angle: float,
    rain_rate: float,
    humidity: float,
    physics: PhysicsConfig | None = None,
) -> float:
    return _canonical_atmospheric_attenuation(
        lat, lon, freq_ghz, elevation_angle, rain_rate, humidity, physics or PhysicsConfig()
    )


def calculate_snr(
    fspl: float,
    l_atm: float,
    config: LinkBudgetConfig,
    bandwidth_hz: float | None = None,
) -> float:
    """Compute the deterministic link-budget SNR estimate in dB."""

    return _canonical_snr(fspl, l_atm, config, bandwidth_hz)


def _band_for_frequency(freq_ghz: float) -> str:
    if freq_ghz < 0.3:
        return "VHF"
    if freq_ghz < 1.0:
        return "UHF"
    if freq_ghz < 2.0:
        return "L"
    if freq_ghz < 4.0:
        return "S"
    if freq_ghz < 8.0:
        return "C"
    if freq_ghz < 12.0:
        return "X"
    if freq_ghz < 18.0:
        return "Ku"
    if freq_ghz < 40.0:
        return "Ka"
    return "mmWave"


def _ceil_to_step(value: datetime, step_seconds: int) -> datetime:
    value = value.astimezone(UTC).replace(microsecond=0)
    midnight = value.replace(hour=0, minute=0, second=0)
    elapsed = int((value - midnight).total_seconds())
    remainder = elapsed % step_seconds
    if remainder:
        value += timedelta(seconds=step_seconds - remainder)
    return value


def _skyfield_datetime(value: Any) -> datetime:
    return value.utc_datetime().astimezone(UTC)


def _weather_values(
    frame: pd.DataFrame,
    current_time: datetime,
    fallback: WeatherFallbackConfig | None = None,
) -> tuple[float, float, float, str]:
    fallback_config = fallback or WeatherFallbackConfig()
    if frame.empty:
        return (
            fallback_config.rain_rate_mmh,
            fallback_config.humidity,
            fallback_config.cloud_cover,
            "nominal_fallback",
        )
    key = _naive_utc_timestamp(current_time)
    try:
        row = frame.loc[key]
        if isinstance(row, pd.DataFrame):
            row = row.iloc[0]
        return (
            float(row.get("rain_rate_mmh", fallback_config.rain_rate_mmh)),
            float(row.get("humidity", fallback_config.humidity)),
            float(row.get("cloud_cover", fallback_config.cloud_cover)),
            str(row.get("weather_source", "open_meteo")),
        )
    except (KeyError, TypeError, ValueError):
        return (
            fallback_config.rain_rate_mmh,
            fallback_config.humidity,
            fallback_config.cloud_cover,
            "nominal_fallback",
        )


def _space_values(frame: pd.DataFrame, current_date: date, config: SpaceWeatherConfig) -> tuple[float, float, str]:
    if not frame.empty and current_date in frame.index:
        row = frame.loc[current_date]
        f107 = row.get("f107_flux")
        kp = row.get("k_index")
        has_f107 = pd.notna(f107)
        has_kp = pd.notna(kp)
        if has_f107 and has_kp:
            return float(f107), float(kp), "noaa_swpc"
        if has_f107:
            return float(f107), config.nominal_k_index, "noaa_swpc_f107_only+nominal_fallback_kp"
        if has_kp:
            return config.nominal_f107_flux, float(kp), "noaa_swpc_kp_only+nominal_fallback_f107"
    return config.nominal_f107_flux, config.nominal_k_index, "nominal_fallback"


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _jsonable(value: Any) -> Any:
    if isinstance(value, (datetime, date)):
        return value.isoformat()
    if isinstance(value, Path):
        return str(value)
    if isinstance(value, Mapping):
        return {str(key): _jsonable(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [_jsonable(item) for item in value]
    return value


def _counts_by(df: pd.DataFrame, columns: Sequence[str]) -> list[dict[str, Any]]:
    if df.empty:
        return []
    grouped = df.groupby(list(columns), dropna=False).agg(rows=("pass_id", "size"), passes=("pass_id", "nunique")).reset_index()
    return [_jsonable(row) for row in grouped.to_dict(orient="records")]


def _build_manifest(
    df: pd.DataFrame,
    config: DatasetConfig,
    csv_path: Path,
    tle_records: Mapping[int, TLERecord],
) -> dict[str, Any]:
    manifest = {
        "schema_version": "historical-dataset-v2",
        "config": _jsonable(config.raw_config),
        "resolved_paths": {
            "dataset_dir": str(config.dataset_dir),
            "tle_cache_dir": str(config.tle_cache_path),
            "weather_cache_dir": str(config.weather_cache_path),
            "space_weather_cache_dir": str(config.space_weather_cache_path),
        },
        "seed": config.generation.seed,
        "date_range": {
            "start": config.generation.start_date.isoformat(),
            "end": config.generation.end_date.isoformat(),
        },
        "rows": int(len(df)),
        "passes": int(df["pass_id"].nunique()) if not df.empty else 0,
        "counts": {
            "by_satellite": _counts_by(df, ["satellite_norad", "satellite_name"]),
            "by_station": _counts_by(df, ["station_id"]),
            "by_target": _counts_by(df, ["satellite_norad", "station_id"]),
        },
        "tle": {
            str(norad_id): {
                "name": record.name,
                "epoch": record.epoch.isoformat(),
                "source": record.source,
                "cache_path": str(record.cache_path) if record.cache_path else None,
            }
            for norad_id, record in sorted(tle_records.items())
        },
        "weather": {
            "sources": df["weather_source"].value_counts(dropna=False).to_dict() if "weather_source" in df else {},
        },
        "space_weather": {
            "sources": df["space_weather_source"].value_counts(dropna=False).to_dict() if "space_weather_source" in df else {},
        },
        "output": {
            "csv": str(csv_path),
            "sha256": _sha256(csv_path),
        },
    }
    manifest["output_sha256"] = manifest["output"]["sha256"]
    return _jsonable(manifest)


def generate_historical_dataset(
    config: DatasetConfig | str | Path | None = None,
    *,
    config_path: str | Path | None = None,
    force_refresh_tles: bool = False,
) -> pd.DataFrame:
    """Generate the configured satellite × station dataset and manifest."""

    if isinstance(config, (str, Path)):
        dataset_config = load_dataset_config(config)
    elif isinstance(config, DatasetConfig):
        dataset_config = config
    else:
        dataset_config = load_dataset_config(config_path or DEFAULT_CONFIG_PATH)

    generation = dataset_config.generation
    start = datetime.combine(generation.start_date, time.min, tzinfo=UTC)
    end_exclusive = datetime.combine(generation.end_date + timedelta(days=1), time.min, tzinfo=UTC)
    sample_step = generation.sample_step_seconds
    ts = load.timescale()
    rng = np.random.default_rng(generation.seed)
    station_offsets = {
        station.id: float(rng.normal(0.0, dataset_config.physics.noise.station_offset_db_std))
        for station in dataset_config.stations
    }

    weather_by_station: dict[str, pd.DataFrame] = {}
    for station in dataset_config.stations:
        weather_by_station[station.id], _ = _load_weather(
            station,
            start,
            end_exclusive,
            dataset_config.weather_cache_path,
        )
    space_weather = _load_space_weather(
        generation.start_date,
        generation.end_date,
        dataset_config.space_weather,
        dataset_config.space_weather_cache_path,
    )

    tle_records: dict[int, TLERecord] = {}
    satellites: dict[int, EarthSatellite] = {}
    for satellite_config in dataset_config.satellites:
        tle = fetch_tle(
            satellite_config.norad_id,
            dataset_config.tle_cache_path,
            force_refresh=force_refresh_tles,
        )
        tle_records[satellite_config.norad_id] = tle
        satellites[satellite_config.norad_id] = EarthSatellite(tle.line1, tle.line2, tle.name, ts)

    records: list[dict[str, Any]] = []
    print(
        f"Generating {len(dataset_config.satellites)} satellites × {len(dataset_config.stations)} stations "
        f"from {generation.start_date} through {generation.end_date} at {sample_step}s cadence..."
    )
    for satellite_config in dataset_config.satellites:
        tle = tle_records[satellite_config.norad_id]
        satellite = satellites[satellite_config.norad_id]
        link_config_by_station = {
            station.id: LinkBudgetConfig(
                lat=station.lat,
                lon=station.lon,
                elevation_m=station.elevation_m,
                freq_ghz=satellite_config.freq_ghz,
                eirp_dbw=satellite_config.eirp_dbw,
                g_t_dbk=station.g_t_dbk,
                satellite_name=satellite_config.name,
                bandwidth_hz=satellite_config.bandwidth_hz,
                polarization_loss_db=station.polarization_loss_db,
            )
            for station in dataset_config.stations
        }
        for station in dataset_config.stations:
            ground_station = Topos(
                latitude_degrees=station.lat,
                longitude_degrees=station.lon,
                elevation_m=station.elevation_m,
            )
            t0 = ts.utc(start.year, start.month, start.day, start.hour, start.minute, start.second)
            t1 = ts.utc(end_exclusive.year, end_exclusive.month, end_exclusive.day, 0, 0, 0)
            event_times, events = satellite.find_events(
                ground_station,
                t0,
                t1,
                altitude_degrees=station.min_elevation_deg,
            )
            pass_number = 0
            pass_start: datetime | None = None
            for event_time, event in zip(event_times, events):
                event_datetime = _skyfield_datetime(event_time)
                if int(event) == 0:
                    pass_start = event_datetime
                    continue
                if int(event) != 2 or pass_start is None:
                    continue
                pass_end = event_datetime
                pass_number += 1
                pass_id = f"{satellite_config.norad_id}_{station.id}_{pass_number}"
                current_time = _ceil_to_step(max(pass_start, start), sample_step)
                pass_rows: list[dict[str, Any]] = []
                while current_time <= pass_end and current_time < end_exclusive:
                    sky_time = ts.utc(
                        current_time.year,
                        current_time.month,
                        current_time.day,
                        current_time.hour,
                        current_time.minute,
                        current_time.second,
                    )
                    topocentric = (satellite - ground_station).at(sky_time)
                    altitude, azimuth, distance = topocentric.altaz()
                    if distance.km <= 0 or altitude.degrees < station.min_elevation_deg:
                        current_time += timedelta(seconds=sample_step)
                        continue

                    rain, humidity, cloud, weather_source = _weather_values(
                        weather_by_station[station.id],
                        current_time,
                        dataset_config.weather_fallback,
                    )
                    f107, k_index, space_weather_source = _space_values(
                        space_weather,
                        current_time.date(),
                        dataset_config.space_weather,
                    )
                    fspl = float(calculate_fspl(distance.km, satellite_config.freq_ghz))
                    rain_loss, gas_loss = calculate_atmospheric_components(
                        station.lat,
                        station.lon,
                        satellite_config.freq_ghz,
                        altitude.degrees,
                        rain,
                        humidity,
                        dataset_config.physics,
                    )
                    l_atm = rain_loss + gas_loss
                    physics_snr = calculate_snr(fspl, l_atm, link_config_by_station[station.id])
                    scintillation = float(rng.normal(0.0, dataset_config.physics.noise.scintillation_db_std))
                    pointing_loss = float(rng.normal(0.0, dataset_config.physics.noise.pointing_loss_db_std))
                    station_offset = station_offsets[station.id]
                    tle_age_hours = abs((current_time - tle.epoch).total_seconds()) / 3600.0
                    pass_rows.append(
                        {
                            "pass_id": pass_id,
                            "timestamp": current_time.isoformat().replace("+00:00", "Z"),
                            "satellite_name": satellite_config.name,
                            "satellite_norad": satellite_config.norad_id,
                            "station_id": station.id,
                            "station_lat": station.lat,
                            "station_lon": station.lon,
                            "station_elevation_m": station.elevation_m,
                            "freq_ghz": satellite_config.freq_ghz,
                            "band": _band_for_frequency(satellite_config.freq_ghz),
                            "bandwidth_hz": satellite_config.bandwidth_hz,
                            "eirp_dbw": satellite_config.eirp_dbw,
                            "g_t_dbk": station.g_t_dbk,
                            "tle_epoch": tle.epoch.isoformat().replace("+00:00", "Z"),
                            "tle_age_hours": tle_age_hours,
                            "slant_range_km": float(distance.km),
                            "elevation_deg": float(altitude.degrees),
                            "azimuth_deg": float(azimuth.degrees),
                            "rain_rate_mmh": max(0.0, rain),
                            "humidity": humidity,
                            "cloud_cover": cloud,
                            "weather_source": weather_source,
                            "f107_flux": f107,
                            "k_index": k_index,
                            "space_weather_source": space_weather_source,
                            "fspl_db": fspl,
                            "rain_attenuation_db": rain_loss,
                            "gas_attenuation_db": gas_loss,
                            "l_atm_db": l_atm,
                            "snr_db_physics": physics_snr,
                            "scintillation_db": scintillation,
                            "pointing_loss_db": pointing_loss,
                            "station_offset_db": station_offset,
                            "snr_db": physics_snr + scintillation + pointing_loss + station_offset,
                        }
                    )
                    current_time += timedelta(seconds=sample_step)
                if len(pass_rows) >= generation.min_pass_samples:
                    records.extend(pass_rows)
                pass_start = None

    frame = pd.DataFrame(records, columns=DATASET_COLUMNS)
    if not frame.empty:
        frame = frame.sort_values(["timestamp", "satellite_norad", "station_id", "pass_id"]).reset_index(drop=True)
    dataset_config.dataset_dir.mkdir(parents=True, exist_ok=True)
    csv_path = dataset_config.dataset_dir / "historical_training_data.csv"
    manifest_path = dataset_config.dataset_dir / "manifest.json"
    frame.to_csv(csv_path, index=False)
    manifest = _build_manifest(frame, dataset_config, csv_path, tle_records)
    manifest_path.write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    frame.attrs["output_path"] = str(csv_path)
    frame.attrs["manifest_path"] = str(manifest_path)
    print(f"Generated {len(frame)} rows across {frame['pass_id'].nunique() if not frame.empty else 0} passes.")
    print(f"Dataset: {csv_path}")
    print(f"Manifest: {manifest_path}")
    return frame


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", default=str(DEFAULT_CONFIG_PATH), help="Path to dataset YAML configuration")
    parser.add_argument("--refresh-tles", action="store_true", help="Fetch fresh Celestrak TLEs instead of using cache")
    args = parser.parse_args()
    frame = generate_historical_dataset(config_path=args.config, force_refresh_tles=args.refresh_tles)
    print(json.dumps({"rows": len(frame), "passes": int(frame["pass_id"].nunique()) if not frame.empty else 0, **frame.attrs}, indent=2))


if __name__ == "__main__":
    main()
