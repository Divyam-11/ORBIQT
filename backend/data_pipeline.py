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
from bisect import bisect_right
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
    from app.ingest import spacetrack as _spacetrack
except ModuleNotFoundError:  # pragma: no cover - repository-root imports
    from backend.app.ingest import catalog as _catalog
    from backend.app.ingest import celestrak as _celestrak
    from backend.app.ingest import environment as _environment
    from backend.app.ingest import http as _http
    from backend.app.ingest import spacetrack as _spacetrack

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
    from app.ingest.spacetrack import fetch_tle_history as _fetch_tle_history  # type: ignore[no-redef]
    from app.ingest.environment import (  # type: ignore[no-redef]
        fetch_long_historical_space_weather,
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
    from backend.app.ingest.spacetrack import fetch_tle_history as _fetch_tle_history  # type: ignore[no-redef]
    from backend.app.ingest.environment import (  # type: ignore[no-redef]
        fetch_long_historical_space_weather,
        fetch_historical_space_weather,
        get_historical_weather,
    )

try:
    from app.physics import (
        calculate_atmospheric_attenuation as _canonical_atmospheric_attenuation,
        calculate_atmospheric_components as _canonical_atmospheric_components,
        calculate_fspl as _canonical_fspl,
        calculate_ionospheric_loss as _canonical_ionospheric_loss,
        calculate_snr as _canonical_snr,
        rain_height_km as _canonical_rain_height,
    )
except ModuleNotFoundError:  # pragma: no cover - repository-root imports
    from backend.app.physics import (
        calculate_atmospheric_attenuation as _canonical_atmospheric_attenuation,
        calculate_atmospheric_components as _canonical_atmospheric_components,
        calculate_fspl as _canonical_fspl,
        calculate_ionospheric_loss as _canonical_ionospheric_loss,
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
_parse_gfz_kp_f107 = _environment._parse_gfz_kp_f107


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


def fetch_tle_history(
    norad_id: int,
    start: str | date | datetime,
    end: str | date | datetime,
    *,
    cache_dir: str | Path | None = None,
    force_refresh: bool = False,
    timeout: int = DEFAULT_TIMEOUT_SECONDS,
) -> list[TLERecord]:
    """Return Space-Track historical TLEs through a patchable pipeline hook."""

    return _fetch_tle_history(
        norad_id,
        start,
        end,
        cache_dir=cache_dir,
        force_refresh=force_refresh,
        timeout=timeout,
    )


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
    "ionospheric_loss_db",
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


def calculate_ionospheric_loss(
    freq_ghz: float,
    elevation_angle: float,
    f107_flux: float,
    k_index: float,
    physics: PhysicsConfig | None = None,
) -> float:
    """Return the canonical F10.7/Kp-driven ionospheric attenuation term."""

    return _canonical_ionospheric_loss(
        freq_ghz, elevation_angle, f107_flux, k_index, physics or PhysicsConfig()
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


def _space_values(
    frame: pd.DataFrame,
    current_time: date | datetime,
    config: SpaceWeatherConfig,
) -> tuple[float, float, str]:
    if not frame.empty:
        row: Any | None = None
        if isinstance(frame.index, pd.DatetimeIndex):
            target = pd.Timestamp(current_time)
            if target.tzinfo is not None:
                target = target.tz_convert("UTC").tz_localize(None)
            index = frame.index
            if index.tz is not None:
                index = index.tz_convert("UTC").tz_localize(None)
            position = int(index.searchsorted(target, side="right") - 1)
            if position >= 0:
                row = frame.iloc[position]
        else:
            current_date = current_time.date() if isinstance(current_time, datetime) else current_time
            if current_date in frame.index:
                row = frame.loc[current_date]
                if isinstance(row, pd.DataFrame):
                    row = row.iloc[0]
        if row is not None:
            f107 = row.get("f107_flux")
            kp = row.get("k_index")
            source = str(row.get("space_weather_source", "noaa_swpc"))
            has_f107 = pd.notna(f107)
            has_kp = pd.notna(kp)
            if has_f107 and has_kp:
                return float(f107), float(kp), source
            if has_f107:
                return float(f107), config.nominal_k_index, f"{source}_f107_only+nominal_fallback_kp"
            if has_kp:
                return config.nominal_f107_flux, float(kp), f"{source}_kp_only+nominal_fallback_f107"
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
    tle_histories: Mapping[int, Sequence[TLERecord]],
) -> dict[str, Any]:
    latest_tles = {
        int(norad_id): max(records, key=lambda record: record.epoch)
        for norad_id, records in tle_histories.items()
        if records
    }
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
            for norad_id, record in sorted(latest_tles.items())
        },
        "tle_history": {
            str(norad_id): {
                "count": len(records),
                "first_epoch": min(record.epoch for record in records).isoformat(),
                "last_epoch": max(record.epoch for record in records).isoformat(),
                "sources": sorted({record.source for record in records}),
                "cache_paths": sorted({str(record.cache_path) for record in records if record.cache_path}),
            }
            for norad_id, records in sorted(tle_histories.items())
            if records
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


def _sample_time_grid(start: datetime, end_exclusive: datetime, step_seconds: int) -> list[datetime]:
    total_seconds = int((end_exclusive - start).total_seconds())
    sample_count = total_seconds // int(step_seconds)
    return [start + timedelta(seconds=index * int(step_seconds)) for index in range(sample_count)]


def _select_tle_records(
    records: Sequence[TLERecord],
    sample_times: Sequence[datetime],
    max_age_hours: float,
) -> list[TLERecord]:
    """Select the newest element set at or before every sample time."""

    ordered = sorted(records, key=lambda record: record.epoch)
    if not ordered:
        raise TLEFetchError("No historical TLE records were returned")
    epochs = [record.epoch for record in ordered]
    selected: list[TLERecord] = []
    for current_time in sample_times:
        position = bisect_right(epochs, current_time) - 1
        if position < 0:
            raise TLEFetchError(
                f"No historical TLE exists at or before sample {current_time.isoformat()}"
            )
        record = ordered[position]
        age_hours = (current_time - record.epoch).total_seconds() / 3600.0
        if age_hours < -1e-9 or age_hours > float(max_age_hours) + 1e-9:
            raise TLEFetchError(
                f"Historical TLE age {age_hours:.3f} hours exceeds the configured "
                f"limit of {float(max_age_hours):.3f} hours at {current_time.isoformat()}"
            )
        selected.append(record)
    return selected


def _skyfield_times(times: Sequence[datetime], timescale: Any) -> Any:
    return timescale.utc(
        [value.year for value in times],
        [value.month for value in times],
        [value.day for value in times],
        [value.hour for value in times],
        [value.minute for value in times],
        [value.second for value in times],
    )


def _visible_runs(visible: np.ndarray, minimum_length: int) -> list[np.ndarray]:
    indices = np.flatnonzero(visible)
    if indices.size == 0:
        return []
    split_points = np.flatnonzero(np.diff(indices) > 1) + 1
    return [run for run in np.split(indices, split_points) if len(run) >= minimum_length]


def generate_historical_dataset(
    config: DatasetConfig | str | Path | None = None,
    *,
    config_path: str | Path | None = None,
    force_refresh_tles: bool = False,
) -> pd.DataFrame:
    """Generate a paired, historical dataset with a TLE selected per epoch."""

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
    space_weather = fetch_long_historical_space_weather(
        generation.start_date,
        generation.end_date,
        config=dataset_config.space_weather,
        cache_dir=dataset_config.space_weather_cache_path,
    )

    tle_histories: dict[int, list[TLERecord]] = {}
    for satellite_config in dataset_config.satellites:
        history_start = generation.start_date - timedelta(hours=generation.max_tle_age_hours)
        history = fetch_tle_history(
            satellite_config.norad_id,
            history_start,
            generation.end_date,
            cache_dir=dataset_config.tle_cache_path,
            force_refresh=force_refresh_tles,
        )
        tle_histories[satellite_config.norad_id] = history

    records: list[dict[str, Any]] = []
    sample_times = _sample_time_grid(start, end_exclusive, sample_step)
    stations_by_id = {station.id: station for station in dataset_config.stations}
    print(
        f"Generating {len(dataset_config.satellites)} paired satellite/station targets "
        f"from {generation.start_date} through {generation.end_date} at {sample_step}s cadence..."
    )
    for satellite_config in dataset_config.satellites:
        station = stations_by_id[satellite_config.station_id]
        selected_tles = _select_tle_records(
            tle_histories[satellite_config.norad_id],
            sample_times,
            generation.max_tle_age_hours,
        )
        ground_station = Topos(
            latitude_degrees=station.lat,
            longitude_degrees=station.lon,
            elevation_m=station.elevation_m,
        )
        link_config = LinkBudgetConfig(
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
        altitude_values = np.full(len(sample_times), np.nan, dtype=float)
        azimuth_values = np.full(len(sample_times), np.nan, dtype=float)
        distance_values = np.full(len(sample_times), np.nan, dtype=float)
        segment_start = 0
        while segment_start < len(sample_times):
            selected_record = selected_tles[segment_start]
            segment_end = segment_start + 1
            while segment_end < len(sample_times) and selected_tles[segment_end] == selected_record:
                segment_end += 1
            segment_times = _skyfield_times(sample_times[segment_start:segment_end], ts)
            satellite = EarthSatellite(selected_record.line1, selected_record.line2, selected_record.name, ts)
            topocentric = (satellite - ground_station).at(segment_times)
            altitude, azimuth, distance = topocentric.altaz()
            altitude_values[segment_start:segment_end] = np.asarray(altitude.degrees, dtype=float)
            azimuth_values[segment_start:segment_end] = np.asarray(azimuth.degrees, dtype=float)
            distance_values[segment_start:segment_end] = np.asarray(distance.km, dtype=float)
            segment_start = segment_end

        visible = np.isfinite(altitude_values) & (distance_values > 0.0) & (
            altitude_values >= float(station.min_elevation_deg)
        )
        pass_number = 0
        for run in _visible_runs(visible, generation.min_pass_samples):
            pass_number += 1
            pass_id = f"{satellite_config.norad_id}_{station.id}_{pass_number}"
            for index in run:
                current_time = sample_times[int(index)]
                altitude_value = float(altitude_values[index])
                distance_value = float(distance_values[index])
                azimuth_value = float(azimuth_values[index])
                tle = selected_tles[int(index)]
                rain, humidity, cloud, weather_source = _weather_values(
                    weather_by_station[station.id],
                    current_time,
                    dataset_config.weather_fallback,
                )
                f107, k_index, space_weather_source = _space_values(
                    space_weather,
                    current_time,
                    dataset_config.space_weather,
                )
                fspl = float(calculate_fspl(distance_value, satellite_config.freq_ghz))
                rain_loss, gas_loss = calculate_atmospheric_components(
                    station.lat,
                    station.lon,
                    satellite_config.freq_ghz,
                    altitude_value,
                    rain,
                    humidity,
                    dataset_config.physics,
                )
                ionospheric_loss = calculate_ionospheric_loss(
                    satellite_config.freq_ghz,
                    altitude_value,
                    f107,
                    k_index,
                    dataset_config.physics,
                )
                l_atm = rain_loss + gas_loss + ionospheric_loss
                physics_snr = calculate_snr(fspl, l_atm, link_config)
                scintillation = float(rng.normal(0.0, dataset_config.physics.noise.scintillation_db_std))
                pointing_loss = float(rng.normal(0.0, dataset_config.physics.noise.pointing_loss_db_std))
                station_offset = station_offsets[station.id]
                tle_age_hours = (current_time - tle.epoch).total_seconds() / 3600.0
                records.append(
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
                        "slant_range_km": distance_value,
                        "elevation_deg": altitude_value,
                        "azimuth_deg": azimuth_value,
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
                        "ionospheric_loss_db": ionospheric_loss,
                        "l_atm_db": l_atm,
                        "snr_db_physics": physics_snr,
                        "scintillation_db": scintillation,
                        "pointing_loss_db": pointing_loss,
                        "station_offset_db": station_offset,
                        "snr_db": physics_snr + scintillation + pointing_loss + station_offset,
                    }
                )

    frame = pd.DataFrame(records, columns=DATASET_COLUMNS)
    if frame.empty:
        raise RuntimeError("The configured historical window produced no visible pass samples")
    if not frame.empty:
        frame = frame.sort_values(["timestamp", "satellite_norad", "station_id", "pass_id"]).reset_index(drop=True)
    if frame["tle_age_hours"].max() > generation.max_tle_age_hours + 1e-9:
        raise RuntimeError(
            f"Generated TLE age {frame['tle_age_hours'].max():.3f} h exceeds "
            f"the configured limit of {generation.max_tle_age_hours:.3f} h"
        )
    actual_pairs = set(zip(frame["satellite_norad"].astype(int), frame["station_id"].astype(str)))
    expected_pairs = {(satellite.norad_id, satellite.station_id) for satellite in dataset_config.satellites}
    if actual_pairs != expected_pairs:
        raise RuntimeError(f"Generated satellite/station pairs {sorted(actual_pairs)} do not match the catalog {sorted(expected_pairs)}")
    dataset_config.dataset_dir.mkdir(parents=True, exist_ok=True)
    csv_path = dataset_config.dataset_dir / "historical_training_data.csv"
    manifest_path = dataset_config.dataset_dir / "manifest.json"
    frame.to_csv(csv_path, index=False)
    manifest = _build_manifest(frame, dataset_config, csv_path, tle_histories)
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
    parser.add_argument("--refresh-tles", action="store_true", help="Fetch fresh historical Space-Track TLEs instead of using cache")
    args = parser.parse_args()
    frame = generate_historical_dataset(config_path=args.config, force_refresh_tles=args.refresh_tles)
    print(json.dumps({"rows": len(frame), "passes": int(frame["pass_id"].nunique()) if not frame.empty else 0, **frame.attrs}, indent=2))


if __name__ == "__main__":
    main()
