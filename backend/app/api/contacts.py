"""Contact and capacity forecast endpoints."""

from __future__ import annotations

from datetime import timedelta

from fastapi import APIRouter, Query, Request

from ..utils import parse_datetime, utc_now
from .common import not_found, services_from


router = APIRouter(prefix="/api/contacts", tags=["contacts"])


def _split(value: str | None) -> list[str] | None:
    if not value:
        return None
    return [item.strip() for item in value.split(",") if item.strip()]


@router.get("")
def list_contacts(
    request: Request,
    start: str | None = Query(default=None),
    end: str | None = Query(default=None),
    satellites: str | None = Query(default=None),
    stations: str | None = Query(default=None),
) -> list[dict]:
    services = services_from(request)
    horizon_start = parse_datetime(start) if start else utc_now()
    horizon_end = parse_datetime(end) if end else horizon_start + timedelta(hours=services.settings.horizon_hours)
    satellite_names = _split(satellites)
    if satellite_names:
        normalized_names = []
        for value in satellite_names:
            if value.isdigit():
                match = services.tle_store.by_norad(int(value))
                if match:
                    normalized_names.append(match[0])
            else:
                normalized_names.append(value)
        satellite_names = normalized_names
    station_ids = _split(stations)
    contacts = services.contacts.ensure_horizon(horizon_start, horizon_end, satellite_names, station_ids)
    forecasts = services.forecaster.forecast_many(contacts)
    result = []
    for contact in contacts:
        contact.forecast = forecasts.get(contact.id)
        result.append(contact.to_dict())
    return result


@router.get("/{contact_id}")
def get_contact(contact_id: str, request: Request) -> dict:
    services = services_from(request)
    contact = services.contacts.get(contact_id)
    if contact is None:
        raise not_found(f"Contact '{contact_id}' was not found.", "CONTACT_NOT_FOUND")
    forecast = services.forecaster.forecast(contact)
    contact.forecast = forecast
    return contact.to_dict()


@router.get("/{contact_id}/capacity")
def contact_capacity(contact_id: str, request: Request) -> dict:
    services = services_from(request)
    contact = services.contacts.get(contact_id)
    if contact is None:
        raise not_found(f"Contact '{contact_id}' was not found.", "CONTACT_NOT_FOUND")
    forecast = services.forecaster.forecast(contact)
    return {
        "contact_id": contact_id,
        "p10_bytes": forecast.p10_bytes,
        "p50_bytes": forecast.p50_bytes,
        "p90_bytes": forecast.p90_bytes,
        "p10_mb": round(forecast.p10_bytes / 1e6, 3),
        "p50_mb": round(forecast.p50_bytes / 1e6, 3),
        "p90_mb": round(forecast.p90_bytes / 1e6, 3),
        "outage_probability": forecast.outage_probability,
        "model_version": forecast.model_version,
        "issued_at": forecast.issued_at.isoformat(),
        "snr_source": forecast.snr_source,
        "shap_drivers": forecast.drivers,
    }
