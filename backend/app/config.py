"""Runtime configuration for the physics and pairwise-ranking API."""

from __future__ import annotations

import os
from pathlib import Path

from pydantic import BaseModel, Field, field_validator


BACKEND_DIR = Path(__file__).resolve().parents[1]

try:
    from dotenv import load_dotenv

    load_dotenv(BACKEND_DIR / ".env", override=False)
except ImportError:  # pragma: no cover - dependency is declared in requirements.txt
    pass

DEFAULT_DATABASE_PATH = BACKEND_DIR / "data" / "orbiqt.db"
DEFAULT_DATASET_PATH = BACKEND_DIR / "data" / "datasets" / "historical_multi_target_v2" / "historical_training_data.csv"
DEFAULT_RANKER_PATH = BACKEND_DIR / "sat_xai_ranker.json"
DEFAULT_CATALOG_PATH = BACKEND_DIR / "config" / "dataset.yaml"
DEFAULT_CPSS_CHECKPOINT_PATH = BACKEND_DIR / "models" / "cpss_schema2.pt"
DEFAULT_CPSS_BINS_PATH = BACKEND_DIR / "data" / "seeds" / "eurosat_bins.npz"
DEFAULT_CPSS_MISSION_CONFIG_PATH = BACKEND_DIR / "data" / "seeds" / "mission_config.yaml"
DEFAULT_CPSS_FLEET_SEED_PATH = BACKEND_DIR / "data" / "seeds" / "cpss_fleet.json"


class LinkBudgetConfig(BaseModel):
    """Client request plus the catalog-resolved values used by the physics path.

    The RF and station fields are optional at the HTTP boundary because the
    catalog fills them.  They intentionally have no mission-specific numeric
    defaults: a request must resolve against ``dataset.yaml`` before it can be
    used for a calculation.
    """

    lat: float | None = Field(default=None, ge=-90.0, le=90.0)
    lon: float | None = Field(default=None, ge=-180.0, le=180.0)
    elevation_m: float | None = Field(default=None, ge=0.0, le=10000.0)
    freq_ghz: float | None = Field(default=None, gt=0.01, le=100.0)
    eirp_dbw: float | None = Field(default=None, ge=-100.0, le=100.0)
    g_t_dbk: float | None = Field(default=None, ge=-100.0, le=100.0)
    bandwidth_hz: float | None = Field(default=None, gt=0.0)
    polarization_loss_db: float | None = Field(default=None, ge=0.0, le=100.0)
    modulation: str | None = Field(default=None, max_length=64)
    coding: str | None = Field(default=None, max_length=128)
    analog_voice: bool | None = None
    bandwidth_assumption: str | None = Field(default=None, max_length=2000)
    pairing: str | None = Field(default=None, max_length=32)
    station_id: str | None = Field(default=None, max_length=64)
    satellite_name: str = Field(..., min_length=1, max_length=160)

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
    catalog_config_path: str = str(DEFAULT_CATALOG_PATH)
    # TLE age is measured from the element epoch; fetch interval is measured
    # from the last successful provider/cache acquisition.
    tle_warn_age_hours: float = Field(default=24.0, gt=0.0)
    tle_max_age_hours: float = Field(default=72.0, gt=0.0)
    # Four fetches a day keeps the served epoch well inside tle_max_age_hours
    # instead of grazing it; a 24 h interval let elements reach ~29 h past epoch.
    tle_refresh_interval_hours: float = Field(default=6.0, gt=0.0)
    tle_cache_dir: str = str(BACKEND_DIR / "data" / "tle_cache")
    # Refresh the live inputs on a schedule instead of making the first request
    # after the interval elapses pay for the fetch.  Disabled in tests and CI.
    background_refresh_enabled: bool = True
    background_weather_hours: int = Field(default=12, ge=1, le=168)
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
    # Training-set means are safer than the old arbitrary values when NOAA is
    # unavailable.  They are fallback values only; the runtime space-weather
    # service normally supplies the current observations.
    nominal_f107_flux: float = Field(default=103.2, gt=0.0)
    nominal_k_index: float = Field(default=1.76, ge=0.0, le=9.0)
    live_weather_enabled: bool = True
    space_weather_cache_dir: str = str(BACKEND_DIR / "data" / "space_weather_cache")
    space_weather_cache_max_age_hours: float = Field(default=3.0, gt=0.0)
    cors_origins: list[str] = Field(default_factory=lambda: ["*"])
    # Optional server-side Gemini narrative for the SHAP decision receipt.
    # Never expose this value through a frontend/public environment variable.
    gemini_api_key: str | None = Field(default=None, repr=False)
    gemini_model: str = Field(default="gemini-2.5-flash", min_length=1, max_length=128)
    gemini_timeout_s: float = Field(default=30.0, ge=5.0, le=120.0)

    # ── CPSS scheduling policy runtime ────────────────────────────────────
    # Defaults reproduce the corrected operating point (schema 2, lambda=13):
    # a geometry-coupled link budget, explicit request tasking, a multi-station
    # ground segment with backhaul delay, and the analytic coordination factor.
    # These are contract values, not preferences — the policy was trained
    # against them and reads observations built from them.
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

    # ── corrected environment (schema 2) ──────────────────────────────────
    # Channel: the S-band budget at 10 MHz, with a frame decoding only when a
    # Rayleigh draw clears the modem threshold. Under the published fixed-SNR
    # environment decode success is independent of geometry, and the channel
    # factor has nothing to represent.
    cpss_link_bandwidth_hz: float = Field(default=1e7, gt=0.0)
    cpss_decode_required_snr_db: float = Field(default=3.0)
    # Target identity: a 2D equal-area cell, roughly 111 km at every latitude.
    cpss_target_cell_deg: float = Field(default=1.0, gt=0.0, le=45.0)
    cpss_target_window_steps: int = Field(default=60, ge=1, le=10_000)
    cpss_novelty_history_steps: int = Field(default=60, ge=1, le=10_000)
    # Terrestrial backhaul between stations. Two stations disagree for this
    # long, which is what a real ground segment costs.
    cpss_gs_sync_delay_steps: int = Field(default=30, ge=0, le=10_000)
    # Belief confidence decay. The published operating point disables it: the
    # decay was destroying most of the belief's value on validation seeds.
    cpss_belief_confidence_tau: float = Field(default=1e9, gt=0.0)
    # Task demand. Coordination only exists when several satellites can serve
    # the same customer request, so the request population is part of the
    # environment rather than an optional extra.
    cpss_demand_requests: int = Field(default=800, ge=1, le=100_000)
    cpss_demand_footprint_deg: float = Field(default=2.0, gt=0.0, le=45.0)
    # Real tasking concentrates on regions of interest rather than spreading
    # evenly, and how tightly it clusters is what decides whether two
    # satellites ever hold the same request — that is, whether the
    # coordination factor has anything to arbitrate. Raising the footprint and
    # the clustering is the controlled way to make contention common; see the
    # sender-election study, where election is worth four times as much under
    # congestion as at natural workload.
    cpss_demand_cluster_fraction: float = Field(default=0.5, ge=0.0, le=1.0)
    cpss_demand_cluster_sigma_deg: float = Field(default=6.0, gt=0.0, le=90.0)
    cpss_demand_deadline_min_steps: int = Field(default=120, ge=1, le=100_000)
    cpss_demand_deadline_max_steps: int = Field(default=600, ge=1, le=100_000)
    cpss_seed: int = Field(default=0, ge=0)

    @classmethod
    def from_env(cls, database_path: str | None = None) -> "Settings":
        values: dict[str, object] = {}
        env_map = {
            "ORBIQT_DATABASE_PATH": "database_path",
            "ORBIQT_DATASET_PATH": "dataset_path",
            "ORBIQT_RANKER_PATH": "ranker_path",
            "ORBIQT_CATALOG_PATH": "catalog_config_path",
            "ORBIQT_TLE_CACHE_DIR": "tle_cache_dir",
            "ORBIQT_SPACE_WEATHER_CACHE_DIR": "space_weather_cache_dir",
            "ORBIQT_CPSS_CHECKPOINT_PATH": "cpss_checkpoint_path",
            "ORBIQT_CPSS_BINS_PATH": "cpss_bins_path",
            "ORBIQT_CPSS_MISSION_CONFIG_PATH": "cpss_mission_config_path",
            "ORBIQT_CPSS_FLEET_SEED_PATH": "cpss_fleet_seed_path",
            "ORBIQT_CPSS_PROFILE_ID": "cpss_profile_id",
            "ORBIQT_CPSS_DEVICE": "cpss_device",
            "GEMINI_API_KEY": "gemini_api_key",
            "GEMINI_MODEL": "gemini_model",
            "ORBIQT_GEMINI_MODEL": "gemini_model",
        }
        numeric_env_map = {
            "ORBIQT_TLE_WARN_AGE_HOURS": ("tle_warn_age_hours", float),
            "ORBIQT_TLE_MAX_AGE_HOURS": ("tle_max_age_hours", float),
            "ORBIQT_TLE_REFRESH_INTERVAL_HOURS": ("tle_refresh_interval_hours", float),
            "ORBIQT_BACKGROUND_WEATHER_HOURS": ("background_weather_hours", int),
            "ORBIQT_SPACE_WEATHER_CACHE_MAX_AGE_HOURS": ("space_weather_cache_max_age_hours", float),
            "ORBIQT_CPSS_STEP_SECONDS": ("cpss_step_seconds", float),
            "ORBIQT_CPSS_MAX_STEPS": ("cpss_max_steps", int),
            "ORBIQT_CPSS_STREAM_STEPS": ("cpss_stream_steps", int),
            "ORBIQT_CPSS_STREAM_INTERVAL_S": ("cpss_stream_interval_s", float),
            "ORBIQT_CPSS_ISL_RANGE_KM": ("cpss_isl_range_km", float),
            "ORBIQT_CPSS_GS_ELEVATION_DEG": ("cpss_gs_elevation_deg", float),
            "ORBIQT_CPSS_BATTERY_MAX_WH": ("cpss_battery_max_wh", float),
            "ORBIQT_CPSS_LAMBDA": ("cpss_lambda", float),
            "ORBIQT_CPSS_LINK_BANDWIDTH_HZ": ("cpss_link_bandwidth_hz", float),
            "ORBIQT_CPSS_DECODE_SNR_DB": ("cpss_decode_required_snr_db", float),
            "ORBIQT_CPSS_GS_SYNC_DELAY_STEPS": ("cpss_gs_sync_delay_steps", int),
            "ORBIQT_CPSS_NOVELTY_HISTORY_STEPS": ("cpss_novelty_history_steps", int),
            "ORBIQT_CPSS_DEMAND_REQUESTS": ("cpss_demand_requests", int),
            "ORBIQT_CPSS_DEMAND_FOOTPRINT_DEG": ("cpss_demand_footprint_deg", float),
            "ORBIQT_CPSS_DEMAND_CLUSTER_FRACTION": ("cpss_demand_cluster_fraction", float),
            "ORBIQT_CPSS_DEMAND_CLUSTER_SIGMA_DEG": ("cpss_demand_cluster_sigma_deg", float),
            "ORBIQT_CPSS_DEMAND_DEADLINE_MIN_STEPS": ("cpss_demand_deadline_min_steps", int),
            "ORBIQT_CPSS_DEMAND_DEADLINE_MAX_STEPS": ("cpss_demand_deadline_max_steps", int),
            "ORBIQT_CPSS_SEED": ("cpss_seed", int),
            "GEMINI_TIMEOUT_S": ("gemini_timeout_s", float),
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
        for env_name, field_name in (
            ("ORBIQT_LIVE_WEATHER", "live_weather_enabled"),
            ("ORBIQT_BACKGROUND_REFRESH", "background_refresh_enabled"),
        ):
            raw = os.getenv(env_name)
            if raw is not None:
                values[field_name] = raw.strip().lower() in {"1", "true", "yes", "on"}
        origins = os.getenv("ORBIQT_CORS_ORIGINS")
        if origins:
            values["cors_origins"] = [item.strip() for item in origins.split(",") if item.strip()]
        return cls(**values)
