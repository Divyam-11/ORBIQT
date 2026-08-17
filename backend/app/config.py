"""Runtime configuration for the physics and pairwise-ranking API."""

from __future__ import annotations

import os
from pathlib import Path

from pydantic import BaseModel, Field, field_validator


BACKEND_DIR = Path(__file__).resolve().parents[1]
DEFAULT_DATABASE_PATH = BACKEND_DIR / "data" / "orbiqt.db"
DEFAULT_DATASET_PATH = BACKEND_DIR / "data" / "datasets" / "historical_multi_target_v1" / "historical_training_data.csv"
DEFAULT_RANKER_PATH = BACKEND_DIR / "sat_xai_ranker.json"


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

    @classmethod
    def from_env(cls, database_path: str | None = None) -> "Settings":
        values: dict[str, object] = {}
        env_map = {
            "ORBIQT_DATABASE_PATH": "database_path",
            "ORBIQT_DATASET_PATH": "dataset_path",
            "ORBIQT_RANKER_PATH": "ranker_path",
        }
        for env_name, field_name in env_map.items():
            raw = os.getenv(env_name)
            if raw is not None:
                values[field_name] = raw
        if database_path:
            values["database_path"] = database_path
        live_weather = os.getenv("ORBIQT_LIVE_WEATHER")
        if live_weather is not None:
            values["live_weather_enabled"] = live_weather.strip().lower() in {"1", "true", "yes", "on"}
        origins = os.getenv("ORBIQT_CORS_ORIGINS")
        if origins:
            values["cors_origins"] = [item.strip() for item in origins.split(",") if item.strip()]
        return cls(**values)
