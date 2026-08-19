"""Runtime configuration for the physics and pairwise-ranking API."""

from __future__ import annotations

import os
from pathlib import Path

from pydantic import BaseModel, Field, field_validator


BACKEND_DIR = Path(__file__).resolve().parents[1]
DEFAULT_DATABASE_PATH = BACKEND_DIR / "data" / "orbiqt.db"
DEFAULT_DATASET_PATH = BACKEND_DIR / "data" / "datasets" / "historical_multi_target_v1" / "historical_training_data.csv"
DEFAULT_RANKER_PATH = BACKEND_DIR / "sat_xai_ranker.json"
DEFAULT_CPSS_CHECKPOINT_PATH = BACKEND_DIR / "models" / "cpss_lambda13.pt"
DEFAULT_CPSS_BINS_PATH = BACKEND_DIR / "data" / "seeds" / "eurosat_bins.npz"
DEFAULT_CPSS_MISSION_CONFIG_PATH = BACKEND_DIR / "data" / "seeds" / "mission_config.yaml"
DEFAULT_CPSS_FLEET_SEED_PATH = BACKEND_DIR / "data" / "seeds" / "cpss_fleet.json"


class LinkBudgetConfig(BaseModel):
    """Physics inputs accepted by the live pass and orbit endpoints."""

    lat: float = Field(default=30.3398, ge=-90.0, le=90.0)
    lon: float = Field(default=76.3869, ge=-180.0, le=180.0)
    elevation_m: float = Field(default=250.0, ge=0.0, le=10000.0)
    freq_ghz: float = Field(default=12.0, gt=0.01, le=100.0)
    eirp_dbw: float = Field(default=50.0, ge=-100.0, le=100.0)
    g_t_dbk: float = Field(default=15.0, ge=-100.0, le=100.0)
    satellite_name: str = Field(default="SENTINEL-1A", min_length=1, max_length=160)

    @field_validator("satellite_name")
    @classmethod
    def strip_satellite_name(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("satellite_name must not be blank")
        return value


class Settings(BaseModel):
    database_path: str = str(DEFAULT_DATABASE_PATH)
    dataset_path: str = str(DEFAULT_DATASET_PATH)
    ranker_path: str = str(DEFAULT_RANKER_PATH)
    contact_min_elevation_deg: float = Field(default=10.0, ge=0.0, le=90.0)
    contact_sample_seconds: int = Field(default=60, ge=10, le=600)
    acquisition_delay_s: int = Field(default=20, ge=0, le=600)
    protocol_overhead_frac: float = Field(default=0.12, ge=0.0, lt=1.0)
    retransmission_allowance_frac: float = Field(default=0.05, ge=0.0, lt=1.0)
    bandwidth_hz: float = Field(default=36e6, gt=0.0)
    symbol_rate: float = Field(default=2e6, gt=0.0)
    nominal_rain_rate_mmh: float = Field(default=0.0, ge=0.0)
    nominal_humidity: float = Field(default=50.0, ge=0.0, le=100.0)
    nominal_cloud_cover: float = Field(default=0.0, ge=0.0, le=100.0)
    nominal_f107_flux: float = Field(default=135.0, gt=0.0)
    nominal_k_index: float = Field(default=2.0, ge=0.0, le=9.0)
    live_weather_enabled: bool = False
    cors_origins: list[str] = Field(default_factory=lambda: ["*"])

    # ── CPSS scheduling policy runtime ────────────────────────────────────
    # Defaults reproduce the published operating point (lambda=13, N=10) so a
    # default deployment serves the same configuration the results describe.
    cpss_checkpoint_path: str = str(DEFAULT_CPSS_CHECKPOINT_PATH)
    cpss_bins_path: str = str(DEFAULT_CPSS_BINS_PATH)
    cpss_mission_config_path: str = str(DEFAULT_CPSS_MISSION_CONFIG_PATH)
    cpss_fleet_seed_path: str = str(DEFAULT_CPSS_FLEET_SEED_PATH)
    cpss_profile_id: str = "orbiqt-eo-fleet"
    cpss_device: str = "cpu"
    # Intra-op thread count for the policy. Defaults to single-threaded: the
    # per-step batch is one row per satellite, so parallel kernels buy nothing,
    # and constraining the pool avoids the OpenMP runtime clash that occurs on
    # macOS when a BLAS-linked import (numpy/skyfield) precedes torch.
    cpss_torch_threads: int = Field(default=1, ge=1, le=64)
    cpss_channel_horizon: int = Field(default=12, ge=1, le=64)
    cpss_step_seconds: float = Field(default=60.0, gt=0.0)
    cpss_max_steps: int = Field(default=4000, ge=1, le=100_000)
    cpss_stream_steps: int = Field(default=720, ge=1, le=100_000)
    cpss_stream_interval_s: float = Field(default=0.25, ge=0.0, le=10.0)
    cpss_isl_range_km: float = Field(default=5000.0, gt=0.0)
    cpss_max_neighbors: int = Field(default=9, ge=1, le=64)
    cpss_gs_elevation_deg: float = Field(default=5.0, ge=-90.0, le=90.0)
    cpss_battery_max_wh: float = Field(default=100.0, gt=0.0)
    # Power model mirrors the simulator the policy was trained against:
    # bus and readout electronics always draw, the imager draws while sensing,
    # and the transmitter draws while downlinking.
    cpss_power_bus_w: float = Field(default=1.0, ge=0.0)
    cpss_power_sensor_w: float = Field(default=0.5, ge=0.0)
    cpss_power_imager_w: float = Field(default=3.0, ge=0.0)
    cpss_power_tx_w: float = Field(default=15.0, ge=0.0)
    cpss_power_solar_w: float = Field(default=5.0, ge=0.0)
    cpss_battery_kill_wh: float = Field(default=0.10, ge=0.0)
    cpss_lambda: float = Field(default=13.0, ge=0.0)
    cpss_grid_bins: int = Field(default=360, ge=1, le=3600)

    @classmethod
    def from_env(cls, database_path: str | None = None) -> "Settings":
        values: dict[str, object] = {}
        env_map = {
            "ORBIQT_DATABASE_PATH": "database_path",
            "ORBIQT_DATASET_PATH": "dataset_path",
            "ORBIQT_RANKER_PATH": "ranker_path",
            "ORBIQT_CPSS_CHECKPOINT_PATH": "cpss_checkpoint_path",
            "ORBIQT_CPSS_BINS_PATH": "cpss_bins_path",
            "ORBIQT_CPSS_MISSION_CONFIG_PATH": "cpss_mission_config_path",
            "ORBIQT_CPSS_FLEET_SEED_PATH": "cpss_fleet_seed_path",
            "ORBIQT_CPSS_PROFILE_ID": "cpss_profile_id",
            "ORBIQT_CPSS_DEVICE": "cpss_device",
        }
        numeric_env_map = {
            "ORBIQT_CPSS_STEP_SECONDS": ("cpss_step_seconds", float),
            "ORBIQT_CPSS_MAX_STEPS": ("cpss_max_steps", int),
            "ORBIQT_CPSS_STREAM_STEPS": ("cpss_stream_steps", int),
            "ORBIQT_CPSS_STREAM_INTERVAL_S": ("cpss_stream_interval_s", float),
            "ORBIQT_CPSS_ISL_RANGE_KM": ("cpss_isl_range_km", float),
            "ORBIQT_CPSS_GS_ELEVATION_DEG": ("cpss_gs_elevation_deg", float),
            "ORBIQT_CPSS_BATTERY_MAX_WH": ("cpss_battery_max_wh", float),
            "ORBIQT_CPSS_LAMBDA": ("cpss_lambda", float),
        }
        for env_name, field_name in env_map.items():
            raw = os.getenv(env_name)
            if raw is not None:
                values[field_name] = raw
        for env_name, (field_name, caster) in numeric_env_map.items():
            raw = os.getenv(env_name)
            if raw is None or not raw.strip():
                continue
            try:
                values[field_name] = caster(raw.strip())
            except ValueError:
                continue
        if database_path:
            values["database_path"] = database_path
        live_weather = os.getenv("ORBIQT_LIVE_WEATHER")
        if live_weather is not None:
            values["live_weather_enabled"] = live_weather.strip().lower() in {"1", "true", "yes", "on"}
        origins = os.getenv("ORBIQT_CORS_ORIGINS")
        if origins:
            values["cors_origins"] = [item.strip() for item in origins.split(",") if item.strip()]
        return cls(**values)
