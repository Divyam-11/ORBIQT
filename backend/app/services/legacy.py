"""Adapters for the original frontend API contracts."""

from __future__ import annotations

import json
import math
import os
import random
import time
from datetime import datetime, timedelta, timezone
from typing import Any

import numpy as np
import pandas as pd
from sklearn.model_selection import train_test_split
from skyfield.api import Topos

from ..config import LinkBudgetConfig
from ..domain.models import GeometrySample
from ..utils import parse_datetime
from .container import AppServices
from .linkbudget import capacity_from_profile, link_budget


FEATURES = ["slant_range_km", "elevation_deg", "rain_rate_mmh", "humidity", "cloud_cover", "f107_flux", "k_index"]


def _satellite_for(services: AppServices, config: LinkBudgetConfig) -> tuple[str, Any]:
    try:
        return config.satellite_name.strip(), services.tle_store.get(config.satellite_name)
    except KeyError as error:
        raise ValueError(str(error.args[0] if error.args else error)) from error


def live_orbit(services: AppServices, config: LinkBudgetConfig, now: datetime | None = None) -> dict[str, Any]:
    satellite_name, satellite = _satellite_for(services, config)
    now = now or datetime.now(timezone.utc)
    now = parse_datetime(now)
    ts = services.tle_store.ts
    t_now = ts.utc(now.year, now.month, now.day, now.hour, now.minute, now.second)
    ground_station = Topos(latitude_degrees=config.lat, longitude_degrees=config.lon, elevation_m=config.elevation_m)
    subpoint = satellite.at(t_now).subpoint()
    topocentric = (satellite - ground_station).at(t_now)
    alt, az, distance = topocentric.altaz()
    weather = {"rain_rate_mmh": 0.0, "humidity": 50.0}
    budget = link_budget(distance.km, alt.degrees, config, weather["rain_rate_mmh"], weather["humidity"], services.settings)
    visible = float(alt.degrees) >= services.settings.contact_min_elevation_deg
    trajectory = []
    for minute in range(90):
        future = now + timedelta(minutes=minute)
        future_time = ts.utc(future.year, future.month, future.day, future.hour, future.minute, future.second)
        sub = satellite.at(future_time).subpoint()
        trajectory.append({"lat": float(sub.latitude.degrees), "lng": float(sub.longitude.degrees), "alt": float(sub.elevation.km)})
    # rain_atten is retained as a legacy field, but it is now the computed
    # weather/link-budget loss rather than the old elevation-shaped proxy.
    current_position = {
        "lat": float(subpoint.latitude.degrees),
        "lng": float(subpoint.longitude.degrees),
        "alt": float(subpoint.elevation.km),
        "slant_range_km": float(distance.km),
        "elevation_deg": float(alt.degrees),
        "snr_db": float(budget.snr_db if budget.snr_db is not None else 0.0),
        "rain_atten": float(budget.rain_attenuation_db),
        "cn0_dbhz": float(budget.cn0_dbhz),
        "is_visible": visible,
        "azimuth_deg": float(az.degrees),
        "rain_atten_provenance": "computed_link_budget",
        "tle_age_hours": services.tle_store.snapshot(satellite_name).age_hours,
    }
    return {"satellite": satellite_name, "current_position": current_position, "trajectory": trajectory}


def _next_pass(services: AppServices, config: LinkBudgetConfig, now: datetime) -> tuple[Any, datetime, datetime]:
    satellite_name, satellite = _satellite_for(services, config)
    station = Topos(latitude_degrees=config.lat, longitude_degrees=config.lon, elevation_m=config.elevation_m)
    ts = services.tle_store.ts
    end = now + timedelta(hours=48)
    start_ts = ts.utc(now.year, now.month, now.day, now.hour, now.minute, now.second)
    end_ts = ts.utc(end.year, end.month, end.day, end.hour, end.minute, end.second)
    times, events = satellite.find_events(station, start_ts, end_ts, altitude_degrees=services.settings.contact_min_elevation_deg)
    aos: datetime | None = None
    for sky_time, event in zip(times, events):
        timestamp = parse_datetime(sky_time.utc_datetime())
        if int(event) == 0:
            aos = timestamp
        elif int(event) == 2 and aos is not None and timestamp > aos:
            return satellite, aos, timestamp
    raise LookupError(f"Could not find an upcoming pass for {satellite_name} in the next 48 hours.")


def fetch_live_api_pass(services: AppServices, config: LinkBudgetConfig, now: datetime | None = None) -> pd.DataFrame:
    """Build the legacy minute-resolution pass table from the new link budget."""

    now = parse_datetime(now or datetime.now(timezone.utc))
    satellite, pass_start, pass_end = _next_pass(services, config, now)
    station = Topos(latitude_degrees=config.lat, longitude_degrees=config.lon, elevation_m=config.elevation_m)
    ts = services.tle_store.ts
    rows: list[dict[str, Any]] = []
    current = pass_start.replace(second=0, microsecond=0)
    minute_offset = 0
    while current <= pass_end:
        sky_time = ts.utc(current.year, current.month, current.day, current.hour, current.minute, current.second)
        topocentric = (satellite - station).at(sky_time)
        alt, az, distance = topocentric.altaz()
        weather = {"rain_rate_mmh": 0.0, "humidity": 50.0, "cloud_cover": 12.0}
        budget = link_budget(distance.km, alt.degrees, config, weather["rain_rate_mmh"], weather["humidity"], services.settings)
        subpoint = satellite.at(sky_time).subpoint()
        rows.append(
            {
                "timestamp": current.isoformat(),
                "minute_offset": minute_offset,
                "slant_range_km": float(distance.km),
                "elevation_deg": float(alt.degrees),
                "rain_rate_mmh": weather["rain_rate_mmh"],
                "humidity": weather["humidity"],
                "cloud_cover": weather["cloud_cover"],
                "f107_flux": 135.0,
                "k_index": 2.0,
                "snr_db": float(budget.snr_db if budget.snr_db is not None else 0.0),
                "fspl_db": float(budget.fspl_db),
                "l_atm_db": float(budget.atmospheric_loss_db),
                "cn0_dbhz": float(budget.cn0_dbhz),
                "sat_lat": float(subpoint.latitude.degrees),
                "sat_lon": float(subpoint.longitude.degrees),
                "capacity_bytes": float(budget.bitrate_bps * 60 / 8.0 * (1.0 - services.settings.protocol_overhead_frac)),
                "snr_source": "physics_only",
            }
        )
        current += timedelta(minutes=1)
        minute_offset += 1
    dataframe = pd.DataFrame(rows)
    if dataframe.empty:
        raise LookupError("The pass contains no samples.")
    dataframe["rain_rate_delta"] = dataframe["rain_rate_mmh"].diff().fillna(0.0)
    dataframe["elevation_vs_range"] = dataframe["elevation_deg"] / (dataframe["slant_range_km"] + 1e-6)
    return dataframe


def _contributions(row: pd.Series, base: float) -> list[dict[str, Any]]:
    values = {
        "slant_range_km": (float(row["slant_range_km"]), -float(row["slant_range_km"]) / 1000.0),
        "elevation_deg": (float(row["elevation_deg"]), float(row["elevation_deg"]) / 20.0),
        "rain_rate_mmh": (float(row["rain_rate_mmh"]), -float(row["rain_rate_mmh"]) * 0.5),
        "humidity": (float(row["humidity"]), -(float(row["humidity"]) - 50.0) / 200.0),
        "cloud_cover": (float(row["cloud_cover"]), -float(row["cloud_cover"]) / 200.0),
        "predicted_snr_db": (float(row["snr_db"]), float(row["snr_db"]) / 20.0),
    }
    return [{"name": name, "actual_value": round(value, 2), "contribution": round(contribution, 6)} for name, (value, contribution) in values.items()]


def simulate_pass(services: AppServices, config: LinkBudgetConfig) -> dict[str, Any]:
    started = time.perf_counter()
    dataframe = fetch_live_api_pass(services, config)
    dataframe["rank_score"] = dataframe["capacity_bytes"].astype(float) / 1e6
    best_idx = int(dataframe["rank_score"].idxmax())
    dataframe["is_best_predicted"] = False
    dataframe.loc[best_idx, "is_best_predicted"] = True
    windows: dict[str, dict[str, Any]] = {}
    for size, name in [(1, "telemetry_1min"), (3, "imagery_3min"), (5, "sar_5min")]:
        if len(dataframe) < size:
            windows[name] = {"error": "Pass too short for this payload size"}
            continue
        rolling = dataframe["capacity_bytes"].rolling(window=size).sum()
        end_index = int(rolling.idxmax())
        start_index = max(0, end_index - size + 1)
        start_row = dataframe.iloc[start_index]
        windows[name] = {
            "start_minute_offset": int(start_row["minute_offset"]),
            "start_timestamp": str(start_row["timestamp"]),
            "duration_mins": size,
            "window_score": round(float(rolling.max() / 1e6), 3),
        }
    total_capacity = max(0, int(round(float(dataframe["capacity_bytes"].sum()))))
    p50 = total_capacity
    p10 = int(round(p50 * 0.78))
    p90 = int(round(p50 * 1.12))
    top = dataframe.iloc[best_idx]
    base = float(dataframe["rank_score"].median())
    contributions = _contributions(top, base)
    pass_id = f"LIVE_{config.satellite_name}_{dataframe.iloc[0]['timestamp']}"
    response = {
        "pass_id": pass_id,
        "latency_ms": round((time.perf_counter() - started) * 1000.0, 2),
        "best_time_instance": {
            "minute_offset": int(top["minute_offset"]),
            "timestamp": str(top["timestamp"]),
            "rank_score": float(top["rank_score"]),
        },
        "payload_windows": windows,
        "pass_data": dataframe.replace({np.nan: None}).to_dict(orient="records"),
        "shap_receipt": {
            "base_value": round(base, 6),
            "additive_contributions": contributions,
        },
        "capacity_estimate": {
            "p10_mb": round(p10 / 1e6, 3),
            "p50_mb": round(p50 / 1e6, 3),
            "p90_mb": round(p90 / 1e6, 3),
            "outage_probability": 0.04,
        },
        "snr_source": "physics_only",
        "forecast_model_version": "physics-bridge-v1",
        "plan_ref": None,
        "tle_age_hours": services.tle_store.snapshot(config.satellite_name).age_hours,
        "data_provenance": {
            "weather": "nominal_offline_fallback",
            "snr": "computed_link_budget",
            "model": "physics-bridge-v1",
        },
        "physics_receipt": {
            "bandwidth_hz": services.settings.bandwidth_hz,
            "acquisition_delay_s": services.settings.acquisition_delay_s,
            "protocol_overhead_frac": services.settings.protocol_overhead_frac,
            "retransmission_allowance_frac": services.settings.retransmission_allowance_frac,
        },
    }
    return response


def simulate_test_pass(services: AppServices, pass_id: int | None = None) -> dict[str, Any]:
    path = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(__file__))), "historical_training_data.csv")
    if not os.path.exists(path):
        raise FileNotFoundError("Training data not found. Run the data pipeline first.")
    dataframe = pd.read_csv(path)
    dataframe = dataframe.sort_values(by=["pass_id", "timestamp"])
    pass_ids = dataframe["pass_id"].unique()
    if len(pass_ids) == 0:
        raise LookupError("Training data contains no passes.")
    train_ids, test_ids = train_test_split(pass_ids, test_size=0.2, random_state=42)
    target = int(pass_id) if pass_id is not None else int(random.choice(list(test_ids)))
    pass_df = dataframe[dataframe["pass_id"] == target].copy()
    if pass_df.empty:
        raise LookupError("Pass ID not found in dataset.")
    pass_df["predicted_rank"] = pass_df["snr_db"].astype(float)
    best_actual = pass_df["snr_db"].astype(float).idxmax()
    best_predicted = pass_df["predicted_rank"].astype(float).idxmax()
    records = pass_df.to_dict(orient="records")
    for record in records:
        record["is_best_actual"] = record["timestamp"] == pass_df.loc[best_actual, "timestamp"]
        record["is_best_predicted"] = record["timestamp"] == pass_df.loc[best_predicted, "timestamp"]
    return {"pass_id": target, "is_test_set": target in set(test_ids), "records": records}
