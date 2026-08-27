"""Configuration and catalogue loading for the historical data pipeline."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import date, datetime
from pathlib import Path
from typing import Any, Mapping, Sequence

try:
    import yaml
except ModuleNotFoundError as exc:  # pragma: no cover - dependency error is actionable
    raise RuntimeError("PyYAML is required to load backend/config/dataset.yaml") from exc


BACKEND_DIR = Path(__file__).resolve().parents[2]
DEFAULT_CONFIG_PATH = BACKEND_DIR / "config" / "dataset.yaml"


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
    base_dir: Path = field(default=BACKEND_DIR, repr=False, compare=False)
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


load_config = load_dataset_config
