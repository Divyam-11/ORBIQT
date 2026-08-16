"""Runtime configuration and request models.

The service deliberately has useful offline defaults.  A capstone demo should
still be able to create a plan and replay a pass when Open-Meteo, SatNOGS, or
an optional LLM is unavailable.
"""

from __future__ import annotations

import os
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, Field, field_validator


BACKEND_DIR = Path(__file__).resolve().parents[1]
DEFAULT_DATABASE_PATH = BACKEND_DIR / "data" / "orbiqt.db"


class LinkBudgetConfig(BaseModel):
    """The legacy link-budget request contract, now with safe bounds."""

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
    horizon_hours: int = Field(default=24, ge=1, le=72)
    contact_min_elevation_deg: float = Field(default=10.0, ge=0.0, le=90.0)
    contact_sample_seconds: int = Field(default=60, ge=10, le=600)
    acquisition_delay_s: int = Field(default=20, ge=0, le=600)
    protocol_overhead_frac: float = Field(default=0.12, ge=0.0, lt=1.0)
    retransmission_allowance_frac: float = Field(default=0.05, ge=0.0, lt=1.0)
    bandwidth_hz: float = Field(default=36e6, gt=0.0)
    symbol_rate: float = Field(default=2e6, gt=0.0)
    commit_weight: float = Field(default=1.0, gt=0.0)
    flex_weight: float = Field(default=0.3, gt=0.0)
    solver_time_limit_s: float = Field(default=10.0, gt=0.0, le=60.0)
    monte_carlo_trials: int = Field(default=1500, ge=100, le=10000)
    monte_carlo_seed: int = 1337
    solver_seed: int = 42
    live_weather_enabled: bool = False
    tle_refresh_enabled: bool = False
    snr_model_dir: str | None = None
    cors_origins: list[str] = Field(default_factory=lambda: ["*"])
    gemini_api_key: str | None = None

    @classmethod
    def from_env(cls, database_path: str | None = None) -> "Settings":
        """Build settings without requiring pydantic-settings at runtime."""

        values: dict[str, object] = {}
        env_map = {
            "ORBIQT_DATABASE_PATH": "database_path",
            "ORBIQT_HORIZON_HOURS": "horizon_hours",
            "ORBIQT_LIVE_WEATHER": "live_weather_enabled",
            "ORBIQT_TLE_REFRESH": "tle_refresh_enabled",
            "ORBIQT_SNR_MODEL_DIR": "snr_model_dir",
            "ORBIQT_GEMINI_API_KEY": "gemini_api_key",
        }
        for env_name, field_name in env_map.items():
            raw = os.getenv(env_name)
            if raw is None:
                continue
            if field_name in {"horizon_hours"}:
                values[field_name] = int(raw)
            elif field_name in {"live_weather_enabled", "tle_refresh_enabled"}:
                values[field_name] = raw.lower() in {"1", "true", "yes", "on"}
            else:
                values[field_name] = raw
        if database_path:
            values["database_path"] = database_path
        origins = os.getenv("ORBIQT_CORS_ORIGINS")
        if origins:
            values["cors_origins"] = [item.strip() for item in origins.split(",") if item.strip()]
        return cls(**values)


Priority = Literal["critical", "high", "routine", "bulk"]
ProductState = Literal["waiting", "scheduled", "in_transit", "partial", "delivered", "expired"]
