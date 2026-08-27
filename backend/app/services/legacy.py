"""Physics-driven orbit/pass adapters and pairwise-ranker serving."""

from __future__ import annotations

import random
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
from fastapi import HTTPException
from skyfield.api import Topos

from ..api.schemas import SourceProvenance
from ..config import LinkBudgetConfig
from ..utils import parse_datetime, utc_now
from .catalog import link_budget_provenance, resolve_link_budget
from .container import AppServices
from .linkbudget import link_budget
from .ranker import FEATURES


_FRESHNESS_ORDER = {"fresh": 0, "stale": 1, "expired": 2}
_SOURCE_ALIASES = {
    "open_meteo": "open_meteo_forecast",
    "open-meteo": "open_meteo_forecast",
    "persisted": "cache",
    "registered": "cache",
    "seed": "cache",
}


def _canonical_source(value: Any, default: str) -> str:
    source = str(value or default).strip()
    return _SOURCE_ALIASES.get(source.casefold(), source or default)


def _provenance_time(value: Any, fallback: datetime) -> datetime:
    if value is None:
        return fallback
    try:
        return parse_datetime(value if isinstance(value, (str, datetime)) else str(value))
    except (TypeError, ValueError):
        return fallback


def _provenance_detail(
    raw: dict[str, Any],
    *,
    source: str,
    freshness: str,
    degraded: bool,
    age_seconds: float | None,
) -> str | None:
    explicit = raw.get("detail")
    if explicit:
        return str(explicit)
    source_detail = raw.get("source_detail")
    if source == "noaa_swpc" and source_detail and str(source_detail) != "noaa_swpc":
        return f"Partial NOAA SWPC feed: {source_detail}."
    if source == "nominal_fallback":
        return "Provider unavailable; nominal values are being used."
    if source == "cache":
        return "Using the last cached value because a live provider response was unavailable."
    if freshness == "expired":
        age = f" ({age_seconds / 3600.0:.1f} hours old)" if age_seconds is not None else ""
        return f"This input has expired{age}; refresh is required."
    if freshness == "stale":
        age = f" ({age_seconds / 3600.0:.1f} hours old)" if age_seconds is not None else ""
        return f"This input is stale{age}."
    if degraded:
        return "The provider returned a degraded input."
    return None


def _normalise_source_provenance(
    raw: dict[str, Any] | None,
    *,
    default_source: str,
    freshness: str | None = None,
    age_seconds: float | None = None,
    valid_until: datetime | None = None,
    degraded: bool | None = None,
    detail: str | None = None,
    now: datetime | None = None,
) -> dict[str, Any]:
    """Convert a service provenance dict into the public contract."""

    raw = raw if isinstance(raw, dict) else {}
    current = parse_datetime(now or utc_now())
    source = _canonical_source(raw.get("source"), default_source)
    retrieved_at = _provenance_time(
        raw.get("retrieved_at") or raw.get("issued_at"),
        current,
    )
    if age_seconds is None:
        raw_age = raw.get("age_seconds")
        if raw_age is not None:
            try:
                age_seconds = max(0.0, float(raw_age))
            except (TypeError, ValueError):
                age_seconds = None
        if age_seconds is None:
            age_seconds = max(0.0, (current - retrieved_at).total_seconds())
    raw_degraded = raw.get("degraded")
    is_degraded = bool(
        degraded
        if degraded is not None
        else raw_degraded if raw_degraded is not None else source == "nominal_fallback"
    )
    is_degraded = is_degraded or source == "nominal_fallback"
    if freshness not in _FRESHNESS_ORDER:
        raw_freshness = str(raw.get("freshness", "")).strip().casefold()
        freshness = raw_freshness if raw_freshness in _FRESHNESS_ORDER else None
    if freshness is None:
        freshness = "stale" if is_degraded else "fresh"
    if valid_until is None and raw.get("valid_until") is not None:
        valid_until = _provenance_time(raw.get("valid_until"), current)
    resolved_detail = detail or _provenance_detail(
        raw,
        source=source,
        freshness=freshness,
        degraded=is_degraded,
        age_seconds=age_seconds,
    )
    return SourceProvenance(
        source=source,
        retrieved_at=retrieved_at,
        valid_until=valid_until,
        age_seconds=age_seconds,
        freshness=freshness,
        degraded=is_degraded,
        detail=resolved_detail,
    ).model_dump(mode="json")


def _tle_source_provenance(snapshot: Any, now: datetime | None = None) -> dict[str, Any]:
    current = parse_datetime(now or utc_now())
    freshness = str(snapshot.freshness).strip().casefold()
    if freshness not in _FRESHNESS_ORDER:
        freshness = "stale"
    age_seconds = max(0.0, float(snapshot.age_hours) * 3600.0)
    valid_until = parse_datetime(snapshot.epoch) + timedelta(hours=float(snapshot.max_age_hours))
    source = _canonical_source(snapshot.source, "cache")
    return _normalise_source_provenance(
        {
            "source": source,
            "retrieved_at": snapshot.fetched_at,
        },
        default_source="cache",
        freshness=freshness,
        age_seconds=age_seconds,
        valid_until=valid_until,
        degraded=source != "celestrak" or freshness != "fresh",
        now=current,
    )


def _prediction_provenance(
    services: AppServices,
    station_config: Any,
    satellite_config: Any,
    tle_snapshot: Any,
    weather_provenance: dict[str, Any],
    space_weather_provenance: dict[str, Any],
    catalog_provenance: dict[str, Any],
    *,
    model_version: str,
    rank_source: str,
    include_ranker_status: bool = True,
) -> dict[str, Any]:
    """Build the single provenance block returned by prediction endpoints."""

    tle = _tle_source_provenance(tle_snapshot)
    weather = _normalise_source_provenance(
        weather_provenance,
        default_source="nominal_fallback",
    )
    space_weather = _normalise_source_provenance(
        space_weather_provenance,
        default_source="nominal_fallback",
    )
    overall_freshness = max(
        (tle, weather, space_weather),
        key=lambda item: _FRESHNESS_ORDER[item["freshness"]],
    )["freshness"]

    now = utc_now()
    catalog_path = str(catalog_provenance.get("catalog_path") or getattr(services.catalog, "config_path", ""))
    model_path = str(getattr(getattr(services, "settings", None), "ranker_path", ""))

    def artifact_time(path_value: str) -> str:
        if not path_value:
            return now.isoformat()
        try:
            return datetime.fromtimestamp(Path(path_value).stat().st_mtime, tz=timezone.utc).isoformat()
        except (OSError, TypeError, ValueError):
            return now.isoformat()

    station_source = str(
        getattr(station_config, "source", None)
        or catalog_provenance.get("station_source")
        or ""
    )
    satellite_source = str(
        getattr(satellite_config, "source", None)
        or catalog_provenance.get("satellite_source")
        or ""
    )
    catalog = {
        "station_id": str(station_config.id),
        "satellite": str(satellite_config.name),
        "satellite_norad": int(satellite_config.norad_id),
        "rf_source": "catalog",
        "retrieved_at": str(catalog_provenance.get("retrieved_at") or artifact_time(catalog_path)),
        "source": {
            "station": station_source,
            "satellite": satellite_source,
        },
        "station_source": station_source,
        "satellite_source": satellite_source,
        "catalog_path": str(catalog_provenance.get("catalog_path", "")),
        "pairing": str(catalog_provenance.get("pairing") or "nominal"),
        "bandwidth_assumption": getattr(satellite_config, "bandwidth_assumption", None),
    }
    model: dict[str, Any] = {
        "version": str(model_version),
        "source": str(rank_source),
        "retrieved_at": str(artifact_time(model_path)),
    }
    if include_ranker_status:
        ranker_status = str(getattr(services, "ranker_status", "fallback"))
        if rank_source != "pairwise_ranker" or ranker_status != "loaded":
            model["ranker_status"] = ranker_status if ranker_status != "loaded" else "fallback"

    return {
        "tle": tle,
        "weather": weather,
        "space_weather": space_weather,
        "catalog": catalog,
        "model": model,
        "overall_freshness": overall_freshness,
    }


def _tle_expired_error(snapshot: Any) -> HTTPException:
    detail = {
        "satellite_name": snapshot.name,
        "norad_id": snapshot.norad_id,
        "epoch": snapshot.epoch.isoformat(),
        "age_hours": round(float(snapshot.age_hours), 3),
        "max_age_hours": float(snapshot.max_age_hours),
    }
    return HTTPException(
        status_code=409,
        detail={
            "code": "TLE_EXPIRED",
            "message": (
                f"TLE for {snapshot.name} is too old for prediction "
                f"({snapshot.age_hours:.1f} hours from epoch)."
            ),
            "detail": detail,
        },
    )


def _tle_unavailable_error(config: LinkBudgetConfig, error: Exception) -> HTTPException:
    return HTTPException(
        status_code=503,
        detail={
            "code": "TLE_UNAVAILABLE",
            "message": f"No usable TLE is available for {config.satellite_name}.",
            "detail": {"satellite_name": config.satellite_name, "error": str(error)},
        },
    )


def _ensure_tle_snapshot(services: AppServices, config: LinkBudgetConfig) -> Any:
    try:
        snapshot = services.tle_store.ensure_fresh(config.satellite_name)
    except KeyError as error:
        raise _tle_unavailable_error(config, error) from error
    if snapshot.freshness == "expired":
        raise _tle_expired_error(snapshot)
    return snapshot


def _satellite_for(services: AppServices, config: LinkBudgetConfig) -> tuple[str, Any]:
    satellite_config = services.catalog.satellite(config.satellite_name)
    snapshot = _ensure_tle_snapshot(services, config)
    try:
        return satellite_config.name, services.tle_store.get(snapshot.name)
    except KeyError as error:
        raise _tle_unavailable_error(config, error) from error


def _weather_provenance(
    station: Any,
    snapshot: dict[str, Any],
) -> dict[str, Any]:
    valid_time = str(snapshot.get("valid_time") or datetime.now(timezone.utc).isoformat())
    retrieved_at = str(snapshot.get("retrieved_at") or snapshot.get("issued_at") or datetime.now(timezone.utc).isoformat())
    station_id = getattr(station, "id", None)
    if station_id is None:
        station_id = station.get("id", "station") if isinstance(station, dict) else "station"
    return {
        "source": str(snapshot.get("source") or "nominal_fallback"),
        "retrieved_at": retrieved_at,
        "valid_from": valid_time,
        "valid_until": valid_time,
        "station_id": str(station_id),
        "degraded": bool(snapshot.get("degraded", snapshot.get("source") == "nominal_fallback")),
    }


def _nominal_space_weather(
    services: AppServices,
    start: datetime,
    end: datetime,
) -> tuple[dict[str, dict[str, float]], dict[str, Any]]:
    """Return an explicit compatibility fallback for minimal test services."""

    retrieved_at = datetime.now(timezone.utc).isoformat()
    values: dict[str, dict[str, float]] = {}
    current = start.replace(second=0, microsecond=0)
    end = end.replace(second=0, microsecond=0)
    while current <= end:
        values[current.isoformat()] = {
            "f107_flux": float(services.settings.nominal_f107_flux),
            "k_index": float(services.settings.nominal_k_index),
        }
        current += timedelta(minutes=1)
    return values, {
        "source": "nominal_fallback",
        "retrieved_at": retrieved_at,
        "observation_date": None,
        "degraded": True,
        "source_detail": "nominal_fallback",
        "valid_from": start.replace(second=0, microsecond=0).isoformat(),
        "valid_until": end.isoformat(),
    }


def _space_weather_series(
    services: AppServices,
    start: datetime,
    end: datetime,
) -> tuple[dict[str, dict[str, float]], dict[str, Any]]:
    service = getattr(services, "space_weather", None)
    if service is None:
        return _nominal_space_weather(services, start, end)
    return service.series_for(start, end)


def _space_weather_current(
    services: AppServices,
) -> tuple[dict[str, float], dict[str, Any]]:
    service = getattr(services, "space_weather", None)
    if service is None:
        values, provenance = _nominal_space_weather(services, utc_now(), utc_now())
        return values[next(iter(values))], provenance
    return service.current()


def live_orbit(
    services: AppServices,
    config: LinkBudgetConfig,
    now: datetime | None = None,
    *,
    provenance: dict[str, Any] | None = None,
) -> dict[str, Any]:
    config, station_config, satellite_config = resolve_link_budget(services.catalog, config)
    satellite_name, satellite = _satellite_for(services, config)
    now = parse_datetime(now or datetime.now(timezone.utc))
    weather = services.weather.snapshot_for(station_config, now)
    weather_provenance = _weather_provenance(station_config, weather)
    space_weather, space_weather_provenance = _space_weather_current(services)
    tle_snapshot = services.tle_store.snapshot(satellite_name)
    ts = services.tle_store.ts
    t_now = ts.utc(now.year, now.month, now.day, now.hour, now.minute, now.second)
    ground_station = Topos(latitude_degrees=station_config.lat, longitude_degrees=station_config.lon, elevation_m=station_config.elevation_m)
    subpoint = satellite.at(t_now).subpoint()
    topocentric = (satellite - ground_station).at(t_now)
    alt, az, distance = topocentric.altaz()
    budget = link_budget(
        distance.km,
        alt.degrees,
        config,
        weather["rain_rate_mmh"],
        weather["humidity"],
        services.settings,
        space_weather["f107_flux"],
        space_weather["k_index"],
        services.catalog.config.physics,
    )
    visible = float(alt.degrees) >= station_config.min_elevation_deg
    trajectory = []
    for minute in range(90):
        future = now + timedelta(minutes=minute)
        future_time = ts.utc(future.year, future.month, future.day, future.hour, future.minute, future.second)
        sub = satellite.at(future_time).subpoint()
        trajectory.append({"lat": float(sub.latitude.degrees), "lng": float(sub.longitude.degrees), "alt": float(sub.elevation.km)})
    current_position = {
        "lat": float(subpoint.latitude.degrees),
        "lng": float(subpoint.longitude.degrees),
        "alt": float(subpoint.elevation.km),
        "slant_range_km": float(distance.km),
        "elevation_deg": float(alt.degrees),
        "snr_db": float(budget.snr_db if budget.snr_db is not None else 0.0),
        "rain_atten": float(budget.rain_attenuation_db),
        "gas_atten": float(budget.gas_attenuation_db),
        "ionospheric_loss_db": float(budget.ionospheric_loss_db),
        "atmospheric_loss_db": float(budget.atmospheric_loss_db),
        "cn0_dbhz": float(budget.cn0_dbhz),
        "is_visible": visible,
        "azimuth_deg": float(az.degrees),
        "rain_atten_provenance": "computed_link_budget",
        "weather_source": weather_provenance["source"],
        "f107_flux": space_weather["f107_flux"],
        "k_index": space_weather["k_index"],
        "space_weather_source": space_weather_provenance["source"],
        "tle_age_hours": tle_snapshot.age_hours,
        "tle_freshness": tle_snapshot.freshness,
    }
    if provenance is None:
        provenance = link_budget_provenance(
            config,
            config,
            station_config,
            satellite_config,
            services.catalog.config_path,
        )
    prediction_provenance = _prediction_provenance(
        services,
        station_config,
        satellite_config,
        tle_snapshot,
        weather_provenance,
        space_weather_provenance,
        provenance,
        model_version="physics-only",
        rank_source="physics_only",
        include_ranker_status=False,
    )
    return {
        "satellite": satellite_name,
        "current_position": current_position,
        "trajectory": trajectory,
        "weather": weather_provenance,
        "space_weather": space_weather_provenance,
        "provenance": prediction_provenance,
        "data_provenance": {
            "weather": weather_provenance["source"],
            "weather_provenance": weather_provenance,
            "space_weather": space_weather_provenance["source"],
            "space_weather_provenance": space_weather_provenance,
            "pairing": provenance.get("pairing"),
            "bandwidth_assumption": provenance.get("bandwidth_assumption"),
            "config": provenance,
            "tle": services.tle_store.metadata(satellite_name),
        },
    }


def _next_pass(services: AppServices, config: LinkBudgetConfig, now: datetime) -> tuple[Any, datetime, datetime]:
    config, station_config, _satellite_config = resolve_link_budget(services.catalog, config)
    satellite_name, satellite = _satellite_for(services, config)
    station = Topos(latitude_degrees=station_config.lat, longitude_degrees=station_config.lon, elevation_m=station_config.elevation_m)
    ts = services.tle_store.ts
    end = now + timedelta(hours=48)
    start_ts = ts.utc(now.year, now.month, now.day, now.hour, now.minute, now.second)
    end_ts = ts.utc(end.year, end.month, end.day, end.hour, end.minute, end.second)
    times, events = satellite.find_events(station, start_ts, end_ts, altitude_degrees=station_config.min_elevation_deg)
    aos: datetime | None = None
    for sky_time, event in zip(times, events):
        timestamp = parse_datetime(sky_time.utc_datetime())
        if int(event) == 0:
            aos = timestamp
        elif int(event) == 2 and aos is not None and timestamp > aos:
            return satellite, aos, timestamp
    raise LookupError(f"Could not find an upcoming pass for {satellite_name} in the next 48 hours.")


def fetch_live_api_pass(services: AppServices, config: LinkBudgetConfig, now: datetime | None = None) -> pd.DataFrame:
    """Build a minute-resolution pass table from the canonical link budget."""

    config, station_config, _satellite_config = resolve_link_budget(services.catalog, config)
    now = parse_datetime(now or datetime.now(timezone.utc))
    satellite, pass_start, pass_end = _next_pass(services, config, now)
    weather_series, weather_provenance = services.weather.series_for(station_config, pass_start, pass_end)
    space_weather_series, space_weather_provenance = _space_weather_series(services, pass_start, pass_end)
    station = Topos(latitude_degrees=station_config.lat, longitude_degrees=station_config.lon, elevation_m=station_config.elevation_m)
    ts = services.tle_store.ts
    rows: list[dict[str, Any]] = []
    current = pass_start.replace(second=0, microsecond=0)
    minute_offset = 0
    while current <= pass_end:
        weather_values = weather_series.get(current.isoformat())
        if weather_values is None:
            # series_for normally covers every minute. Keep a defensive path
            # for an unexpected provider-grid mismatch and make the fallback
            # explicit in the response provenance.
            weather_values = {
                "rain_rate_mmh": float(services.settings.nominal_rain_rate_mmh),
                "humidity": float(services.settings.nominal_humidity),
                "cloud_cover": float(services.settings.nominal_cloud_cover),
            }
            weather_provenance = {
                **weather_provenance,
                "source": "nominal_fallback",
                "degraded": True,
            }
        weather = {
            "f107_flux": float(services.settings.nominal_f107_flux),
            "k_index": float(services.settings.nominal_k_index),
            **weather_values,
        }
        space_weather_values = space_weather_series.get(current.isoformat())
        if space_weather_values is None:
            space_weather_values = {
                "f107_flux": float(services.settings.nominal_f107_flux),
                "k_index": float(services.settings.nominal_k_index),
            }
            space_weather_provenance = {
                **space_weather_provenance,
                "source": "nominal_fallback",
                "degraded": True,
                "source_detail": "nominal_fallback",
            }
        weather.update(space_weather_values)
        sky_time = ts.utc(current.year, current.month, current.day, current.hour, current.minute, current.second)
        topocentric = (satellite - station).at(sky_time)
        alt, _az, distance = topocentric.altaz()
        budget = link_budget(
            distance.km,
            alt.degrees,
            config,
            weather["rain_rate_mmh"],
            weather["humidity"],
            services.settings,
            weather["f107_flux"],
            weather["k_index"],
            services.catalog.config.physics,
        )
        bitrate_bps = float(budget.bitrate_bps or 0.0)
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
                "weather_source": weather_provenance["source"],
                "f107_flux": weather["f107_flux"],
                "k_index": weather["k_index"],
                "space_weather_source": space_weather_provenance["source"],
                "snr_db": float(budget.snr_db if budget.snr_db is not None else 0.0),
                "fspl_db": float(budget.fspl_db),
                "l_atm_db": float(budget.atmospheric_loss_db),
                "rain_attenuation_db": float(budget.rain_attenuation_db),
                "gas_attenuation_db": float(budget.gas_attenuation_db),
                "ionospheric_loss_db": float(budget.ionospheric_loss_db),
                "cn0_dbhz": float(budget.cn0_dbhz),
                "sat_lat": float(subpoint.latitude.degrees),
                "sat_lon": float(subpoint.longitude.degrees),
                "capacity_bytes": float(bitrate_bps * 60 / 8.0 * (1.0 - services.settings.protocol_overhead_frac)),
                "bandwidth_hz": budget.bandwidth_hz,
                "modcod": budget.modcod,
                "modulation": budget.modulation,
                "coding": budget.coding,
                "link_margin_db": budget.link_margin_db,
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
    dataframe.attrs["weather_provenance"] = weather_provenance
    dataframe.attrs["space_weather_provenance"] = space_weather_provenance
    return dataframe


def _fallback_contributions(row: pd.Series) -> tuple[float, list[dict[str, Any]]]:
    values = {
        "slant_range_km": (float(row["slant_range_km"]), -float(row["slant_range_km"]) / 1000.0),
        "elevation_deg": (float(row["elevation_deg"]), float(row["elevation_deg"]) / 20.0),
        "rain_rate_mmh": (float(row["rain_rate_mmh"]), -float(row["rain_rate_mmh"]) * 0.5),
        "humidity": (float(row["humidity"]), -(float(row["humidity"]) - 50.0) / 200.0),
        "ionospheric_loss_db": (
            float(row.get("ionospheric_loss_db", 0.0)),
            -float(row.get("ionospheric_loss_db", 0.0)) / 2.0,
        ),
        "f107_flux": (float(row["f107_flux"]), 0.0),
        "k_index": (float(row["k_index"]), 0.0),
    }
    base = float(row["rank_score"]) - sum(contribution for _value, contribution in values.values())
    return base, [
        {"name": name, "actual_value": round(value, 4), "contribution": round(contribution, 6)}
        for name, (value, contribution) in values.items()
    ]


def _rank_live_pass(services: AppServices, dataframe: pd.DataFrame) -> tuple[np.ndarray, str, str]:
    physics_scores = dataframe["capacity_bytes"].astype(float).to_numpy() / 1e6
    if services.ranker is None:
        return physics_scores, "physics-fallback", "physics_fallback"
    try:
        return services.ranker.predict(dataframe), services.ranker.version, "pairwise_ranker"
    except Exception:
        return physics_scores, "physics-fallback", "physics_fallback"


def simulate_pass(
    services: AppServices,
    config: LinkBudgetConfig,
    *,
    provenance: dict[str, Any] | None = None,
) -> dict[str, Any]:
    started = time.perf_counter()
    config, station_config, satellite_config = resolve_link_budget(services.catalog, config)
    if provenance is None:
        provenance = link_budget_provenance(
            config,
            config,
            station_config,
            satellite_config,
            services.catalog.config_path,
        )
    dataframe = fetch_live_api_pass(services, config)
    weather_provenance = dict(dataframe.attrs.get("weather_provenance", {}))
    space_weather_provenance = dict(dataframe.attrs.get("space_weather_provenance", {}))
    tle_snapshot = services.tle_store.snapshot(config.satellite_name)
    scores, model_version, rank_source = _rank_live_pass(services, dataframe)
    dataframe["rank_score"] = scores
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
    top = dataframe.loc[best_idx]
    has_ranker_receipt = services.ranker is not None and rank_source == "pairwise_ranker"
    if has_ranker_receipt:
        try:
            base, contributions = services.ranker.contributions(dataframe.loc[[best_idx]])
        except Exception:
            base, contributions = _fallback_contributions(top)
    else:
        base, contributions = _fallback_contributions(top)

    pass_id = f"LIVE_{config.satellite_name}_{dataframe.iloc[0]['timestamp']}"
    ranked = dataframe.sort_values(["rank_score", "minute_offset"], ascending=[False, True])
    runner_up = None
    if len(ranked) > 1:
        next_best = ranked.iloc[1]
        runner_up = {
            "minute_offset": int(next_best["minute_offset"]),
            "rank_score": float(next_best["rank_score"]),
        }
    response: dict[str, Any] = {
        "pass_id": pass_id,
        "latency_ms": round((time.perf_counter() - started) * 1000.0, 2),
        "best_time_instance": {
            "minute_offset": int(top["minute_offset"]),
            "timestamp": str(top["timestamp"]),
            "rank_score": float(top["rank_score"]),
        },
        "payload_windows": windows,
        "pass_data": dataframe.replace({np.nan: None}).to_dict(orient="records"),
        "weather": weather_provenance,
        "space_weather": space_weather_provenance,
        "provenance": _prediction_provenance(
            services,
            station_config,
            satellite_config,
            tle_snapshot,
            weather_provenance,
            space_weather_provenance,
            provenance,
            model_version=model_version,
            rank_source=rank_source,
        ),
        "capacity_estimate": {
            "p10_mb": round(total_capacity * 0.78 / 1e6, 3),
            "p50_mb": round(total_capacity / 1e6, 3),
            "p90_mb": round(total_capacity * 1.12 / 1e6, 3),
            "outage_probability": 0.04,
        },
        "snr_source": rank_source,
        "model_version": model_version,
        "data_provenance": {
            "weather": weather_provenance.get("source", "nominal_fallback"),
            "weather_provenance": weather_provenance,
            "space_weather": space_weather_provenance.get("source", "nominal_fallback"),
            "space_weather_provenance": space_weather_provenance,
            "snr": "computed_link_budget",
            "ranking": rank_source,
            "model": model_version,
            "pairing": provenance.get("pairing"),
            "source": provenance.get("source"),
            "config": provenance,
            "bandwidth_assumption": satellite_config.bandwidth_assumption,
            "tle": services.tle_store.metadata(config.satellite_name),
        },
        "physics_receipt": {
            "bandwidth_hz": config.bandwidth_hz,
            "station_id": config.station_id,
            "freq_ghz": config.freq_ghz,
            "eirp_dbw": config.eirp_dbw,
            "g_t_dbk": config.g_t_dbk,
            "polarization_loss_db": config.polarization_loss_db,
            "modulation": config.modulation,
            "coding": config.coding,
            "acquisition_delay_s": services.settings.acquisition_delay_s,
            "protocol_overhead_frac": services.settings.protocol_overhead_frac,
            "retransmission_allowance_frac": services.settings.retransmission_allowance_frac,
        },
        "ranker_status": getattr(services, "ranker_status", "fallback"),
    }
    if satellite_config.bandwidth_assumption is not None:
        response["bandwidth_assumption"] = satellite_config.bandwidth_assumption
    response["tle"] = {
        "epoch": tle_snapshot.epoch.isoformat(),
        "age_hours": round(float(tle_snapshot.age_hours), 3),
        "freshness": tle_snapshot.freshness,
        "source": tle_snapshot.source,
    }
    if has_ranker_receipt:
        narrative = services.gemini.explain_rank_decision(
            satellite_name=config.satellite_name,
            pass_id=pass_id,
            minute_offset=int(top["minute_offset"]),
            timestamp=str(top["timestamp"]),
            rank_score=float(top["rank_score"]),
            base_value=float(base),
            contributions=contributions,
            runner_up=runner_up,
        )
        response["shap_receipt"] = {
            "base_value": round(float(base), 6),
            "additive_contributions": contributions,
            **narrative.as_receipt_fields(),
        }
    return response


def _test_pass_ids(dataframe: pd.DataFrame) -> set[str]:
    timestamps = pd.to_datetime(dataframe["timestamp"], utc=True, errors="coerce")
    frame = dataframe.assign(_timestamp=timestamps).dropna(subset=["_timestamp"]).copy()
    starts = frame.groupby("pass_id", sort=False)["_timestamp"].min().sort_values()
    if len(starts) < 2:
        return set(starts.index.astype(str))
    split_index = min(max(1, int(np.floor(len(starts) * 0.8))), len(starts) - 1)
    return set(starts.index.astype(str)[split_index:])


def simulate_test_pass(services: AppServices, pass_id: str | None = None) -> dict[str, Any]:
    if services.ranker is None:
        raise FileNotFoundError(services.ranker_error or "Pairwise ranker is unavailable.")
    path = services.settings.dataset_path
    try:
        dataframe = pd.read_csv(path)
    except FileNotFoundError as error:
        raise FileNotFoundError(f"Training dataset not found: {path}") from error
    if dataframe.empty or "pass_id" not in dataframe.columns:
        raise LookupError("Training dataset contains no usable passes.")
    dataframe["pass_id"] = dataframe["pass_id"].astype(str)
    dataframe = dataframe.sort_values(by=["pass_id", "timestamp"]).copy()
    available_ids = list(dataframe["pass_id"].drop_duplicates())
    test_ids = _test_pass_ids(dataframe)
    target = str(pass_id).strip() if pass_id is not None and str(pass_id).strip() else random.choice(sorted(test_ids or set(available_ids)))
    pass_df = dataframe[dataframe["pass_id"] == target].copy()
    if pass_df.empty:
        raise LookupError(f"Pass ID '{target}' was not found in the training dataset.")
    pass_df["predicted_rank"] = services.ranker.predict(pass_df)
    best_actual = pass_df["snr_db"].astype(float).idxmax()
    best_predicted = pass_df["predicted_rank"].astype(float).idxmax()
    records = pass_df.replace({np.nan: None}).to_dict(orient="records")
    for record in records:
        record["is_best_actual"] = record["timestamp"] == pass_df.loc[best_actual, "timestamp"]
        record["is_best_predicted"] = record["timestamp"] == pass_df.loc[best_predicted, "timestamp"]
    return {"pass_id": target, "is_test_set": target in test_ids, "records": records}
