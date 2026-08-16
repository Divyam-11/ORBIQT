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
import math
import re
from dataclasses import dataclass, field
from datetime import date, datetime, time, timedelta, timezone
from pathlib import Path
from typing import Any, Iterable, Mapping, Sequence

import numpy as np
import pandas as pd
import requests
from skyfield.api import EarthSatellite, Topos, load

try:
    import yaml
except ModuleNotFoundError as exc:  # pragma: no cover - dependency error is actionable
    raise RuntimeError("PyYAML is required to load backend/config/dataset.yaml") from exc


UTC = timezone.utc
MODULE_DIR = Path(__file__).resolve().parent
DEFAULT_CONFIG_PATH = MODULE_DIR / "config" / "dataset.yaml"
DEFAULT_TIMEOUT_SECONDS = 30


class TLEFetchError(RuntimeError):
    """Raised when a real TLE cannot be fetched or loaded from cache."""


@dataclass(frozen=True)
class NoiseConfig:
    scintillation_db_std: float = 0.8
    pointing_loss_db_std: float = 0.4
    station_offset_db_std: float = 1.2


@dataclass(frozen=True)
class PhysicsConfig:
    rain_k: float = 0.0188
    rain_alpha: float = 1.15
    gas_coefficient: float = 0.5
    rain_reference_freq_ghz: float = 12.0
    rain_height_base_km: float = 5.0
    rain_height_latitude_factor_km: float = 0.015
    gas_frequency_exponent: float = 0.5
    noise: NoiseConfig = field(default_factory=NoiseConfig)


@dataclass(frozen=True)
class GenerationConfig:
    start_date: date
    end_date: date
    sample_step_seconds: int = 60
    min_pass_samples: int = 5
    output_dir: str = "data/datasets"
    dataset_name: str = "historical_multi_target_v1"
    seed: int = 1337
    tle_cache_dir: str = "data/tle_cache"
    weather_cache_dir: str = "data/weather_cache"
    space_weather_cache_dir: str = "data/space_weather_cache"


@dataclass(frozen=True)
class StationConfig:
    id: str
    lat: float
    lon: float
    elevation_m: float
    min_elevation_deg: float = 10.0


@dataclass(frozen=True)
class SatelliteConfig:
    name: str
    norad_id: int
    freq_ghz: float
    eirp_dbw: float
    g_t_dbk: float
    bandwidth_hz: float


@dataclass(frozen=True)
class SpaceWeatherConfig:
    f107_url: str = "https://services.swpc.noaa.gov/json/f107_cm_flux.json"
    kp_url: str = "https://services.swpc.noaa.gov/products/noaa-planetary-k-index.json"
    nominal_f107_flux: float = 135.0
    nominal_k_index: float = 2.0


@dataclass(frozen=True)
class WeatherFallbackConfig:
    rain_rate_mmh: float = 0.0
    humidity: float = 50.0
    cloud_cover: float = 0.0


@dataclass(frozen=True)
class DatasetConfig:
    generation: GenerationConfig
    stations: tuple[StationConfig, ...]
    satellites: tuple[SatelliteConfig, ...]
    physics: PhysicsConfig = field(default_factory=PhysicsConfig)
    space_weather: SpaceWeatherConfig = field(default_factory=SpaceWeatherConfig)
    weather_fallback: WeatherFallbackConfig = field(default_factory=WeatherFallbackConfig)
    base_dir: Path = field(default=MODULE_DIR, repr=False, compare=False)
    raw_config: Mapping[str, Any] = field(default_factory=dict, repr=False, compare=False)

    @property
    def output_root(self) -> Path:
        return _resolve_path(self.generation.output_dir, self.base_dir)

    @property
    def dataset_dir(self) -> Path:
        return self.output_root / _safe_name(self.generation.dataset_name)

    @property
    def tle_cache_path(self) -> Path:
        return _resolve_path(self.generation.tle_cache_dir, self.base_dir)

    @property
    def weather_cache_path(self) -> Path:
        return _resolve_path(self.generation.weather_cache_dir, self.base_dir)

    @property
    def space_weather_cache_path(self) -> Path:
        return _resolve_path(self.generation.space_weather_cache_dir, self.base_dir)


@dataclass(frozen=True)
class LinkBudgetConfig:
    """Per-link RF configuration retained for compatibility with callers."""

    lat: float = 30.3398
    lon: float = 76.3869
    elevation_m: float = 250.0
    freq_ghz: float = 12.0
    eirp_dbw: float = 50.0
    g_t_dbk: float = 15.0
    satellite_name: str = "SENTINEL-1A"
    bandwidth_hz: float = 36e6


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


def _safe_name(value: str) -> str:
    cleaned = re.sub(r"[^A-Za-z0-9._-]+", "_", str(value).strip())
    return cleaned or "dataset"


def _resolve_path(value: str | Path, base_dir: Path) -> Path:
    path = Path(value)
    return path if path.is_absolute() else base_dir / path


def _as_date(value: Any, field_name: str) -> date:
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    try:
        return date.fromisoformat(str(value))
    except (TypeError, ValueError) as exc:
        raise ValueError(f"{field_name} must be an ISO date, got {value!r}") from exc


def _as_float(mapping: Mapping[str, Any], key: str, default: float | None = None) -> float:
    value = mapping.get(key, default)
    if value is None:
        raise ValueError(f"Missing required numeric configuration field: {key}")
    try:
        return float(value)
    except (TypeError, ValueError) as exc:
        raise ValueError(f"Configuration field {key} must be numeric, got {value!r}") from exc


def _as_int(mapping: Mapping[str, Any], key: str, default: int | None = None) -> int:
    value = mapping.get(key, default)
    if value is None:
        raise ValueError(f"Missing required integer configuration field: {key}")
    try:
        return int(value)
    except (TypeError, ValueError) as exc:
        raise ValueError(f"Configuration field {key} must be an integer, got {value!r}") from exc


def _mapping(value: Any, name: str) -> Mapping[str, Any]:
    if not isinstance(value, Mapping):
        raise ValueError(f"{name} must be a mapping")
    return value


def load_dataset_config(path: str | Path = DEFAULT_CONFIG_PATH) -> DatasetConfig:
    """Load and validate the YAML dataset configuration."""

    config_path = Path(path).expanduser().resolve()
    if not config_path.exists():
        raise FileNotFoundError(f"Dataset config not found: {config_path}")
    raw = yaml.safe_load(config_path.read_text(encoding="utf-8")) or {}
    root = _mapping(raw, "dataset configuration")
    generation_raw = _mapping(root.get("generation"), "generation")
    start_date = _as_date(generation_raw.get("start_date"), "generation.start_date")
    end_date = _as_date(generation_raw.get("end_date"), "generation.end_date")
    if end_date < start_date:
        raise ValueError("generation.end_date must not be before generation.start_date")

    generation = GenerationConfig(
        start_date=start_date,
        end_date=end_date,
        sample_step_seconds=_as_int(generation_raw, "sample_step_seconds", 60),
        min_pass_samples=_as_int(generation_raw, "min_pass_samples", 5),
        output_dir=str(generation_raw.get("output_dir", "data/datasets")),
        dataset_name=str(generation_raw.get("dataset_name", generation_raw.get("name", "historical_multi_target_v1"))),
        seed=_as_int(generation_raw, "seed", 1337),
        tle_cache_dir=str(generation_raw.get("tle_cache_dir", "data/tle_cache")),
        weather_cache_dir=str(generation_raw.get("weather_cache_dir", "data/weather_cache")),
        space_weather_cache_dir=str(generation_raw.get("space_weather_cache_dir", "data/space_weather_cache")),
    )
    if generation.sample_step_seconds <= 0:
        raise ValueError("generation.sample_step_seconds must be positive")
    if generation.min_pass_samples < 1:
        raise ValueError("generation.min_pass_samples must be at least one")

    station_items = root.get("stations")
    if not isinstance(station_items, Sequence) or isinstance(station_items, (str, bytes)) or not station_items:
        raise ValueError("stations must be a non-empty list")
    stations: list[StationConfig] = []
    for item in station_items:
        station_raw = _mapping(item, "station")
        stations.append(
            StationConfig(
                id=str(station_raw.get("id")),
                lat=_as_float(station_raw, "lat"),
                lon=_as_float(station_raw, "lon"),
                elevation_m=_as_float(station_raw, "elevation_m", station_raw.get("alt")),
                min_elevation_deg=_as_float(station_raw, "min_elevation_deg", 10.0),
            )
        )
    if any(not station.id or station.id == "None" for station in stations):
        raise ValueError("Every station requires a non-empty id")
    if len({station.id for station in stations}) != len(stations):
        raise ValueError("Station ids must be unique")

    satellite_items = root.get("satellites")
    if not isinstance(satellite_items, Sequence) or isinstance(satellite_items, (str, bytes)) or not satellite_items:
        raise ValueError("satellites must be a non-empty list")
    satellites: list[SatelliteConfig] = []
    for item in satellite_items:
        satellite_raw = _mapping(item, "satellite")
        satellites.append(
            SatelliteConfig(
                name=str(satellite_raw.get("name")),
                norad_id=_as_int(satellite_raw, "norad_id"),
                freq_ghz=_as_float(satellite_raw, "freq_ghz"),
                eirp_dbw=_as_float(satellite_raw, "eirp_dbw"),
                g_t_dbk=_as_float(satellite_raw, "g_t_dbk"),
                bandwidth_hz=_as_float(satellite_raw, "bandwidth_hz"),
            )
        )
    if any(not satellite.name or satellite.name == "None" for satellite in satellites):
        raise ValueError("Every satellite requires a non-empty name")
    if len({satellite.norad_id for satellite in satellites}) != len(satellites):
        raise ValueError("Satellite NORAD ids must be unique")
    if any(satellite.freq_ghz <= 0 or satellite.bandwidth_hz <= 0 for satellite in satellites):
        raise ValueError("Satellite frequency and bandwidth must be positive")

    physics_raw = _mapping(root.get("physics", {}), "physics")
    noise_raw = _mapping(physics_raw.get("noise", {}), "physics.noise")
    physics = PhysicsConfig(
        rain_k=_as_float(physics_raw, "rain_k", 0.0188),
        rain_alpha=_as_float(physics_raw, "rain_alpha", 1.15),
        gas_coefficient=_as_float(physics_raw, "gas_coefficient", 0.5),
        rain_reference_freq_ghz=_as_float(physics_raw, "rain_reference_freq_ghz", 12.0),
        rain_height_base_km=_as_float(physics_raw, "rain_height_base_km", 5.0),
        rain_height_latitude_factor_km=_as_float(physics_raw, "rain_height_latitude_factor_km", 0.015),
        gas_frequency_exponent=_as_float(physics_raw, "gas_frequency_exponent", 0.5),
        noise=NoiseConfig(
            scintillation_db_std=_as_float(noise_raw, "scintillation_db_std", 0.8),
            pointing_loss_db_std=_as_float(noise_raw, "pointing_loss_db_std", 0.4),
            station_offset_db_std=_as_float(noise_raw, "station_offset_db_std", 1.2),
        ),
    )
    if physics.rain_reference_freq_ghz <= 0:
        raise ValueError("physics.rain_reference_freq_ghz must be positive")

    space_weather_raw = _mapping(root.get("space_weather", {}), "space_weather")
    space_weather = SpaceWeatherConfig(
        f107_url=str(space_weather_raw.get("f107_url", SpaceWeatherConfig.f107_url)),
        kp_url=str(space_weather_raw.get("kp_url", SpaceWeatherConfig.kp_url)),
        nominal_f107_flux=_as_float(space_weather_raw, "nominal_f107_flux", 135.0),
        nominal_k_index=_as_float(space_weather_raw, "nominal_k_index", 2.0),
    )
    weather_fallback_raw = _mapping(root.get("weather_fallback", {}), "weather_fallback")
    weather_fallback = WeatherFallbackConfig(
        rain_rate_mmh=_as_float(weather_fallback_raw, "rain_rate_mmh", 0.0),
        humidity=_as_float(weather_fallback_raw, "humidity", 50.0),
        cloud_cover=_as_float(weather_fallback_raw, "cloud_cover", 0.0),
    )
    return DatasetConfig(
        generation=generation,
        stations=tuple(stations),
        satellites=tuple(satellites),
        physics=physics,
        space_weather=space_weather,
        weather_fallback=weather_fallback,
        base_dir=config_path.parent.parent,
        raw_config=dict(root),
    )


# Short alias for callers that used the pipeline as a small library.
load_config = load_dataset_config


def calculate_fspl(slant_range_km: float | np.ndarray, freq_ghz: float) -> float | np.ndarray:
    """Free-space path loss in dB for kilometres and GHz."""

    if freq_ghz <= 0:
        raise ValueError("Frequency must be positive")
    distance = np.maximum(np.asarray(slant_range_km, dtype=float), 1e-9)
    result = 20 * np.log10(distance) + 20 * np.log10(freq_ghz) + 92.45
    return float(result) if result.ndim == 0 else result


def rain_height_km(latitude_deg: float, physics: PhysicsConfig | None = None) -> float:
    """Approximate the rain-layer height with a latitude-dependent profile."""

    model = physics or PhysicsConfig()
    return max(1.0, model.rain_height_base_km - model.rain_height_latitude_factor_km * abs(float(latitude_deg)))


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

    del lon  # retained in the public signature for callers that pass station data
    model = physics or PhysicsConfig()
    if freq_ghz <= 0:
        raise ValueError("Frequency must be positive")
    elevation = max(float(elevation_angle), 0.1)
    sin_elevation = max(float(np.sin(np.radians(elevation))), 1e-6)
    frequency_ratio = float(freq_ghz) / model.rain_reference_freq_ghz
    rain_frequency_scale = frequency_ratio**2
    rain_specific = model.rain_k * max(float(rain_rate), 0.0) ** model.rain_alpha * rain_frequency_scale
    rain_path_km = rain_height_km(lat, model) / sin_elevation
    rain_loss = rain_specific * rain_path_km
    gas_loss = (
        model.gas_coefficient
        * max(frequency_ratio, 1e-9) ** model.gas_frequency_exponent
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
    physics: PhysicsConfig | None = None,
) -> float:
    rain_loss, gas_loss = calculate_atmospheric_components(
        lat, lon, freq_ghz, elevation_angle, rain_rate, humidity, physics
    )
    return rain_loss + gas_loss


def calculate_snr(
    fspl: float,
    l_atm: float,
    config: LinkBudgetConfig,
    bandwidth_hz: float | None = None,
) -> float:
    """Compute the deterministic link-budget SNR estimate in dB."""

    bandwidth = config.bandwidth_hz if bandwidth_hz is None else bandwidth_hz
    if bandwidth <= 0:
        raise ValueError("Bandwidth must be positive")
    k_boltzmann_db = -228.6
    bandwidth_db = 10 * np.log10(bandwidth)
    return float(config.eirp_dbw - fspl - l_atm + config.g_t_dbk - k_boltzmann_db - bandwidth_db)


def _http_get(url: str, timeout: int = DEFAULT_TIMEOUT_SECONDS) -> requests.Response:
    try:
        response = requests.get(url, timeout=timeout, headers={"User-Agent": "orbiqt-dataset-builder/2"})
    except TypeError as exc:
        # Small test doubles often expose only (url, timeout); keep the
        # production request explicit while remaining easy to mock offline.
        if "headers" not in str(exc):
            raise
        response = requests.get(url, timeout=timeout)
    if hasattr(response, "raise_for_status"):
        response.raise_for_status()
    elif getattr(response, "status_code", 200) >= 400:
        raise requests.HTTPError(f"HTTP {response.status_code} for {url}")
    return response


def _json_payload(response: requests.Response) -> Any:
    return response.json()


@dataclass(frozen=True)
class TLERecord:
    norad_id: int
    name: str
    line1: str
    line2: str
    epoch: datetime
    source: str
    cache_path: Path | None


def _parse_tle_epoch(line1: str) -> datetime:
    if len(line1) < 32:
        raise ValueError(f"Invalid TLE line 1: {line1!r}")
    year_text = line1[18:20].strip()
    day_text = line1[20:32].strip()
    if not year_text or not day_text:
        raise ValueError(f"TLE epoch is missing from line 1: {line1!r}")
    two_digit_year = int(year_text)
    year = 2000 + two_digit_year if two_digit_year < 57 else 1900 + two_digit_year
    day_of_year = float(day_text)
    return datetime(year, 1, 1, tzinfo=UTC) + timedelta(days=day_of_year - 1.0)


def _parse_tle_text(text: str, norad_id: int, source: str, cache_path: Path | None = None) -> TLERecord:
    lines = [line.strip() for line in text.splitlines() if line.strip()]
    for index, line1 in enumerate(lines):
        if not line1.startswith("1 ") or index + 1 >= len(lines):
            continue
        line2 = lines[index + 1]
        if not line2.startswith("2 "):
            continue
        try:
            candidate_norad = int(line1[2:7])
        except ValueError:
            continue
        if candidate_norad != int(norad_id):
            continue
        name = f"NORAD-{norad_id}"
        if index > 0 and not lines[index - 1].startswith(("1 ", "2 ")):
            name = lines[index - 1]
        return TLERecord(
            norad_id=int(norad_id),
            name=name,
            line1=line1,
            line2=line2,
            epoch=_parse_tle_epoch(line1),
            source=source,
            cache_path=cache_path,
        )
    raise ValueError(f"No TLE for NORAD {norad_id} was found in the response")


def _tle_epoch_token(epoch: datetime) -> str:
    return epoch.astimezone(UTC).strftime("%Y%m%dT%H%M%SZ")


def _cached_tles(norad_id: int, cache_dir: Path) -> list[TLERecord]:
    if not cache_dir.exists():
        return []
    records: list[TLERecord] = []
    for candidate in sorted(cache_dir.glob(f"{int(norad_id)}_*.tle")):
        try:
            records.append(_parse_tle_text(candidate.read_text(encoding="utf-8"), norad_id, "cache", candidate))
        except (OSError, ValueError):
            continue
    return records


def fetch_tle(
    norad_id: int,
    cache_dir: str | Path | None = None,
    *,
    force_refresh: bool = False,
    timeout: int = DEFAULT_TIMEOUT_SECONDS,
) -> TLERecord:
    """Fetch a real Celestrak TLE, using a previously cached real TLE offline."""

    target_cache_dir = Path(cache_dir) if cache_dir is not None else MODULE_DIR / "data" / "tle_cache"
    target_cache_dir.mkdir(parents=True, exist_ok=True)
    cached = _cached_tles(norad_id, target_cache_dir)
    if cached and not force_refresh:
        return max(cached, key=lambda record: record.epoch)

    url = f"https://celestrak.org/NORAD/elements/gp.php?CATNR={int(norad_id)}&FORMAT=TLE"
    try:
        response = _http_get(url, timeout)
        record = _parse_tle_text(response.text, int(norad_id), "celestrak", None)
    except Exception as exc:
        if cached:
            return max(cached, key=lambda item: item.epoch)
        raise TLEFetchError(f"Unable to obtain real TLE for NORAD {norad_id} from {url}: {exc}") from exc

    cache_path = target_cache_dir / f"{record.norad_id}_{_tle_epoch_token(record.epoch)}.tle"
    cache_path.write_text(f"{record.name}\n{record.line1}\n{record.line2}\n", encoding="utf-8")
    return TLERecord(
        norad_id=record.norad_id,
        name=record.name,
        line1=record.line1,
        line2=record.line2,
        epoch=record.epoch,
        source=record.source,
        cache_path=cache_path,
    )


def _parse_datetime_utc(value: str | date | datetime) -> datetime:
    if isinstance(value, datetime):
        result = value
    elif isinstance(value, date):
        result = datetime.combine(value, time.min)
    else:
        result = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    if result.tzinfo is None:
        return result.replace(tzinfo=UTC)
    return result.astimezone(UTC)


def _naive_utc_timestamp(value: Any) -> pd.Timestamp:
    timestamp = pd.Timestamp(value)
    if timestamp.tzinfo is not None:
        timestamp = timestamp.tz_convert("UTC").tz_localize(None)
    return timestamp


def _cache_json(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload), encoding="utf-8")


def _read_cached_json(path: Path) -> Any | None:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None


def _weather_cache_file(cache_dir: Path, station_id: str, start: date, end: date) -> Path:
    return cache_dir / f"{_safe_name(station_id)}_{start.isoformat()}_{end.isoformat()}.json"


def _weather_frame(payload: Mapping[str, Any], start: datetime, end_exclusive: datetime) -> pd.DataFrame:
    hourly = payload.get("hourly", {})
    if not isinstance(hourly, Mapping):
        return pd.DataFrame()
    times = hourly.get("time", [])
    if not times:
        return pd.DataFrame()
    values: dict[str, Any] = {
        "rain_rate_mmh": hourly.get("rain", hourly.get("precipitation", [])),
        "humidity": hourly.get("relative_humidity_2m", []),
        "cloud_cover": hourly.get("cloud_cover", []),
    }
    frame = pd.DataFrame({"time": times, **values})
    frame["time"] = pd.to_datetime(frame["time"], utc=True, errors="coerce")
    frame = frame.dropna(subset=["time"]).set_index("time").sort_index()
    frame.index = frame.index.tz_convert("UTC").tz_localize(None)
    for column in ("rain_rate_mmh", "humidity", "cloud_cover"):
        frame[column] = pd.to_numeric(frame[column], errors="coerce")
    frame = frame[~frame.index.duplicated(keep="last")]
    start_index = _naive_utc_timestamp(start)
    end_index = _naive_utc_timestamp(end_exclusive - timedelta(seconds=1))
    minute_index = pd.date_range(start_index.floor("min"), end_index.floor("min"), freq="min")
    if minute_index.empty:
        return pd.DataFrame()
    frame = frame.reindex(minute_index).interpolate(method="time").ffill().bfill()
    frame["weather_source"] = "open_meteo"
    return frame


def _load_weather(
    station: StationConfig,
    start: datetime,
    end_exclusive: datetime,
    cache_dir: Path,
    timeout: int = DEFAULT_TIMEOUT_SECONDS,
) -> tuple[pd.DataFrame, str]:
    cache_path = _weather_cache_file(cache_dir, station.id, start.date(), (end_exclusive - timedelta(seconds=1)).date())
    payload = _read_cached_json(cache_path)
    if payload is None:
        url = (
            "https://archive-api.open-meteo.com/v1/archive"
            f"?latitude={station.lat}&longitude={station.lon}"
            f"&start_date={start.date().isoformat()}&end_date={(end_exclusive - timedelta(seconds=1)).date().isoformat()}"
            "&hourly=rain,relative_humidity_2m,cloud_cover&timezone=UTC"
        )
        try:
            payload = _json_payload(_http_get(url, timeout))
            _cache_json(cache_path, payload)
        except Exception:
            return pd.DataFrame(), "nominal_fallback"
    frame = _weather_frame(payload, start, end_exclusive)
    if frame.empty:
        return frame, "nominal_fallback"
    return frame, "open_meteo"


def get_historical_weather(
    lat: float,
    lon: float,
    start_date: str | date,
    end_date: str | date,
    *,
    cache_dir: str | Path | None = None,
    station_id: str = "station",
    timeout: int = DEFAULT_TIMEOUT_SECONDS,
) -> pd.DataFrame:
    """Return minute-interpolated Open-Meteo weather data."""

    station = StationConfig(station_id, float(lat), float(lon), 0.0, 0.0)
    start = _parse_datetime_utc(start_date)
    end_exclusive = _parse_datetime_utc(end_date) + timedelta(days=1)
    frame, _ = _load_weather(
        station,
        start,
        end_exclusive,
        Path(cache_dir) if cache_dir is not None else MODULE_DIR / "data" / "weather_cache",
        timeout,
    )
    return frame.drop(columns=["weather_source"], errors="ignore")


def _payload_items(payload: Any) -> Iterable[Mapping[str, Any]]:
    if isinstance(payload, list):
        return [item for item in payload if isinstance(item, Mapping)]
    if isinstance(payload, Mapping):
        for key in ("data", "observations", "values"):
            if isinstance(payload.get(key), list):
                return [item for item in payload[key] if isinstance(item, Mapping)]
        return [payload]
    return []


def _item_value(item: Mapping[str, Any], keys: Sequence[str]) -> Any:
    normalised = {re.sub(r"[^a-z0-9]", "", str(key).lower()): value for key, value in item.items()}
    for key in keys:
        candidate = normalised.get(re.sub(r"[^a-z0-9]", "", key.lower()))
        if candidate is not None:
            return candidate
    return None


def _parse_space_series(payload: Any, value_keys: Sequence[str], start: date, end: date) -> pd.Series:
    rows: list[tuple[date, float]] = []
    for item in _payload_items(payload):
        timestamp_value = _item_value(item, ("time_tag", "time-tag", "time", "date"))
        value = _item_value(item, value_keys)
        if timestamp_value is None or value is None:
            continue
        try:
            parsed_timestamp = pd.Timestamp(timestamp_value)
            parsed_date = parsed_timestamp.date()
            parsed_value = float(value)
        except (TypeError, ValueError):
            continue
        if not math.isfinite(parsed_value) or parsed_value < 0 or not (start <= parsed_date <= end):
            continue
        rows.append((parsed_date, parsed_value))
    if not rows:
        return pd.Series(dtype=float)
    return pd.DataFrame(rows, columns=["date", "value"]).groupby("date")["value"].mean().sort_index()


def _space_weather_cache_file(cache_dir: Path, prefix: str, start: date, end: date) -> Path:
    return cache_dir / f"{prefix}_{start.isoformat()}_{end.isoformat()}.json"


def _load_space_weather(
    start: date,
    end: date,
    config: SpaceWeatherConfig,
    cache_dir: Path,
    timeout: int = DEFAULT_TIMEOUT_SECONDS,
) -> pd.DataFrame:
    f107_path = _space_weather_cache_file(cache_dir, "f107", start, end)
    kp_path = _space_weather_cache_file(cache_dir, "kp", start, end)
    f107_payload = _read_cached_json(f107_path)
    kp_payload = _read_cached_json(kp_path)

    if f107_payload is None:
        try:
            f107_payload = _json_payload(_http_get(config.f107_url, timeout))
            _cache_json(f107_path, f107_payload)
        except Exception:
            f107_payload = None
    if kp_payload is None:
        try:
            kp_payload = _json_payload(_http_get(config.kp_url, timeout))
            _cache_json(kp_path, kp_payload)
        except Exception:
            kp_payload = None

    f107 = _parse_space_series(f107_payload, ("flux", "f107", "f10.7", "f10_7"), start, end) if f107_payload is not None else pd.Series(dtype=float)
    kp = _parse_space_series(kp_payload, ("Kp", "kp_index", "estimated_kp", "kp"), start, end) if kp_payload is not None else pd.Series(dtype=float)
    all_days = sorted(set(f107.index).union(kp.index))
    if not all_days:
        return pd.DataFrame(columns=["f107_flux", "k_index", "space_weather_source"])
    frame = pd.DataFrame(index=pd.Index(all_days, name="date"))
    frame["f107_flux"] = f107.reindex(frame.index)
    frame["k_index"] = kp.reindex(frame.index)
    sources: list[str] = []
    for _, row in frame.iterrows():
        has_f107 = pd.notna(row["f107_flux"])
        has_kp = pd.notna(row["k_index"])
        if has_f107 and has_kp:
            sources.append("noaa_swpc")
        elif has_f107:
            sources.append("noaa_swpc_f107_only")
        else:
            sources.append("noaa_swpc_kp_only")
    frame["space_weather_source"] = sources
    return frame


def fetch_historical_space_weather(
    start_date: str | date | None = None,
    end_date: str | date | None = None,
    *,
    cache_dir: str | Path | None = None,
    config: SpaceWeatherConfig | None = None,
    timeout: int = DEFAULT_TIMEOUT_SECONDS,
) -> pd.DataFrame:
    """Fetch and aggregate NOAA SWPC F10.7 and planetary Kp by UTC date."""

    end = _as_date(end_date or datetime.now(UTC).date(), "end_date")
    start = _as_date(start_date or (end - timedelta(days=30)), "start_date")
    return _load_space_weather(
        start,
        end,
        config or SpaceWeatherConfig(),
        Path(cache_dir) if cache_dir is not None else MODULE_DIR / "data" / "space_weather_cache",
        timeout,
    )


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
                g_t_dbk=satellite_config.g_t_dbk,
                satellite_name=satellite_config.name,
                bandwidth_hz=satellite_config.bandwidth_hz,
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
                            "g_t_dbk": satellite_config.g_t_dbk,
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
