"""Measured/estimated SNR endpoints."""

from __future__ import annotations

from datetime import timedelta
from typing import Any

from fastapi import APIRouter, Query, Request

from ..utils import parse_datetime, utc_now
from ..ml.labels import LabelJoiner
from ..ml.weather_history import HistoricalWeatherService
from .common import not_found, services_from
from .schemas import HarvestRequest


router = APIRouter(prefix="/api", tags=["snr"])


def _satellite_name(services: Any, norad_id: int) -> str:
    match = services.tle_store.by_norad(norad_id)
    return match[0] if match else f"NORAD-{norad_id}"


def _physics_prediction(services: Any, row: Any) -> float | None:
    try:
        station = services.contacts.get_station(str(row["station_id"]))
        observation = {**dict(row), "timestamp": row["t"], "satellite_norad": row["norad_id"], "frequency_hz": row["freq_hz"]}
        sample = {**dict(row), "timestamp": row["t"], "snr_db": row["snr_db"], "frequency_hz": row["freq_hz"]}
        labelled = LabelJoiner(tle_store=services.tle_store, weather=HistoricalWeatherService(enabled=False)).build_labeled_records(observation, station, [sample])
        value = labelled[0].get("predicted_snr_db") if labelled else None
        return float(value) if value is not None else None
    except (KeyError, TypeError, ValueError, IndexError, RuntimeError):
        return None


def _observation_response(services: Any, row: Any, include_physics: bool = False) -> dict[str, Any]:
    response = {
        "satellite": _satellite_name(services, int(row["norad_id"])),
        "norad_id": int(row["norad_id"]),
        "station_id": row["station_id"],
        "frequency_mhz": float(row["freq_hz"]) / 1e6,
        "timestamp": row["t"],
        "signal_db": float(row["signal_db"]),
        "noise_floor_db": float(row["noise_db"]),
        "snr_db": float(row["snr_db"]),
        "source": row["source"],
        "type": "measured",
        "observation_id": row["satnogs_obs_id"] or row["id"],
        "quality": row["quality_flag"],
        "elevation_deg": float(row["elevation_deg"]),
        "azimuth_deg": float(row["azimuth_deg"]),
    }
    if include_physics:
        response["physics_snr_db"] = _physics_prediction(services, row)
    return response


@router.get("/satellite/{norad_id}/snr")
def latest_snr(norad_id: int, request: Request) -> dict[str, Any]:
    services = services_from(request)
    row = services.db.query_one("SELECT * FROM snr_observations WHERE norad_id=? ORDER BY t DESC,id DESC LIMIT 1", (norad_id,))
    if row is not None:
        return _observation_response(services, row)
    match = services.tle_store.by_norad(norad_id)
    if match is None:
        raise not_found(f"No satellite with NORAD {norad_id} is known.", "SATELLITE_NOT_FOUND")
    name, satellite = match
    # A modelled estimate uses the current Patiala geometry and the same link
    # budget as all other paths; it deliberately omits station/observation IDs.
    from skyfield.api import Topos
    from ..config import LinkBudgetConfig
    from ..services.linkbudget import link_budget

    station = services.contacts.get_station("patiala")
    now = utc_now()
    t = services.tle_store.ts.utc(now.year, now.month, now.day, now.hour, now.minute, now.second)
    topocentric = (satellite - Topos(latitude_degrees=station["lat"], longitude_degrees=station["lon"], elevation_m=station["alt"])).at(t)
    alt, _, distance = topocentric.altaz()
    budget = link_budget(distance.km, alt.degrees, LinkBudgetConfig(lat=station["lat"], lon=station["lon"], elevation_m=station["alt"], satellite_name=name), settings=services.settings)
    snr = float(budget.snr_db or 0.0)
    return {
        "satellite": name,
        "norad_id": norad_id,
        "frequency_mhz": 145.8 if norad_id == 25544 else 12000.0,
        "timestamp": now.isoformat(),
        "signal_db": None,
        "noise_floor_db": None,
        "snr_db": snr,
        "source": "Link Budget Model",
        "type": "estimated",
        "quality": "modelled",
        "elevation_deg": float(alt.degrees),
    }


@router.get("/satellite/{norad_id}/snr/history")
def snr_history(norad_id: int, request: Request, days: int = Query(default=7, ge=1, le=365)) -> dict[str, Any]:
    services = services_from(request)
    since = (utc_now() - timedelta(days=days)).isoformat()
    rows = services.db.query_all("SELECT * FROM snr_observations WHERE norad_id=? AND t>=? ORDER BY t", (norad_id, since))
    return {"satellite": _satellite_name(services, norad_id), "norad_id": norad_id, "days": days, "observations": [_observation_response(services, row, include_physics=True) for row in rows]}


@router.get("/snr/observations")
def snr_observations(request: Request, norad: int | None = None, station: str | None = None, limit: int = Query(default=500, ge=1, le=5000)) -> list[dict[str, Any]]:
    services = services_from(request)
    clauses = []
    params: list[Any] = []
    if norad is not None:
        clauses.append("norad_id=?")
        params.append(norad)
    if station:
        clauses.append("station_id=?")
        params.append(station)
    sql = "SELECT * FROM snr_observations" + (" WHERE " + " AND ".join(clauses) if clauses else "") + " ORDER BY t DESC LIMIT ?"
    params.append(limit)
    return [_observation_response(services, row) for row in services.db.query_all(sql, tuple(params))]


@router.post("/snr/harvest")
def harvest_snr(request: Request, payload: HarvestRequest | None = None) -> dict[str, Any]:
    payload = payload or HarvestRequest()
    return services_from(request).satnogs.harvest(payload.norad_id, payload.start, payload.end, payload.limit, payload.station_id)
