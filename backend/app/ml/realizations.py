"""Seeded D4 realisation sampling with correlated regional weather shocks."""

from __future__ import annotations

import math
from datetime import datetime
from typing import Any, Mapping

import numpy as np

from ..domain.capacity import interpolate_quantiles
from ..domain.models import CapacityForecast


def _normal_cdf(value: float) -> float:
    return 0.5 * (1.0 + math.erf(float(value) / math.sqrt(2.0)))


def _forecast_value(forecast: Any, name: str, default: float = 0.0) -> float:
    if isinstance(forecast, CapacityForecast):
        mapping = {"p10": forecast.p10_bytes, "p50": forecast.p50_bytes, "p90": forecast.p90_bytes, "p_outage": forecast.outage_probability}
        return float(mapping.get(name, default))
    if isinstance(forecast, Mapping):
        aliases = {"p10": ("p10", "p10_bytes"), "p50": ("p50", "p50_bytes"), "p90": ("p90", "p90_bytes"), "p_outage": ("p_outage", "outage_probability")}
        for key in aliases[name]:
            if key in forecast:
                try:
                    return float(forecast[key])
                except (TypeError, ValueError):
                    break
    return default


def _station_info(contact: Any, stations: Mapping[str, Any] | None) -> dict[str, float]:
    station_id = getattr(contact, "station_id", None) or (contact.get("station_id") if isinstance(contact, Mapping) else "")
    raw = stations.get(str(station_id), {}) if stations else {}
    if not raw and isinstance(contact, Mapping):
        raw = contact.get("station", {})
    return {"lat": float(raw.get("lat", 0.0) if isinstance(raw, Mapping) else 0.0), "lon": float(raw.get("lon", 0.0) if isinstance(raw, Mapping) else 0.0), "station_id": str(station_id)}


def _contact_time(contact: Any) -> datetime | None:
    value = getattr(contact, "aos", None) or (contact.get("aos") if isinstance(contact, Mapping) else None)
    if isinstance(value, datetime):
        return value
    try:
        return datetime.fromisoformat(str(value).replace("Z", "+00:00")) if value else None
    except ValueError:
        return None


def _distance_km(a: Mapping[str, float], b: Mapping[str, float]) -> float:
    lat1, lat2 = math.radians(a["lat"]), math.radians(b["lat"])
    dlat = lat2 - lat1
    dlon = math.radians(b["lon"] - a["lon"])
    h = math.sin(dlat / 2) ** 2 + math.cos(lat1) * math.cos(lat2) * math.sin(dlon / 2) ** 2
    return 6371.0 * 2.0 * math.asin(min(1.0, math.sqrt(max(0.0, h))))


class RealisationTrace(dict[str, int]):
    """Mapping-compatible trace with the certificate metadata attached."""

    def __init__(self, *args: Any, metadata: Mapping[str, Any] | None = None, **kwargs: int) -> None:
        super().__init__(*args, **kwargs)
        self.metadata = dict(metadata or {})

    def to_dict(self) -> dict[str, Any]:
        return {"actual_bytes": dict(self), "metadata": dict(self.metadata)}


def _region_key(info: Mapping[str, float], block: str) -> str:
    # Five-degree cells provide shared regional weather while retaining a
    # deterministic fallback for stations outside the seeded station table.
    return f"{block}:{round(info['lat'] / 5.0):.0f}:{round(info['lon'] / 5.0):.0f}"


def sample_realisation(
    contacts: Mapping[str, Any] | list[Any],
    forecasts: Mapping[str, Any],
    stations: Mapping[str, Any] | None = None,
    seed: int = 1337,
    correlation: float = 0.7,
    block_hours: int = 3,
) -> RealisationTrace:
    """Sample capacities with outage draws and correlated station weather."""

    rng = np.random.default_rng(int(seed))
    items = list(contacts.items()) if isinstance(contacts, Mapping) else [(getattr(item, "id", str(index)), item) for index, item in enumerate(contacts)]
    info: dict[str, dict[str, float]] = {str(contact_id): _station_info(contact, stations) for contact_id, contact in items}
    blocks: dict[str, float] = {}
    for contact_id, contact in items:
        timestamp = _contact_time(contact)
        block = timestamp.strftime("%Y-%m-%dT%H") if timestamp else "unknown"
        if timestamp:
            hour = (timestamp.hour // max(1, block_hours)) * max(1, block_hours)
            block = timestamp.strftime("%Y-%m-%dT") + f"{hour:02d}"
        key = _region_key(info[str(contact_id)], block)
        blocks.setdefault(key, float(rng.normal(0.0, 1.0)))
    outputs: dict[str, int] = {}
    trace_contacts: dict[str, dict[str, Any]] = {}
    for contact_id, contact in items:
        contact_id = str(contact_id)
        forecast = forecasts.get(contact_id)
        if forecast is None:
            outputs[contact_id] = 0
            trace_contacts[contact_id] = {"missing_forecast": True}
            continue
        outage_probability = min(1.0, max(0.0, _forecast_value(forecast, "p_outage")))
        if float(rng.random()) < outage_probability:
            outputs[contact_id] = 0
            trace_contacts[contact_id] = {"outage": True, "p_outage": outage_probability}
            continue
        timestamp = _contact_time(contact)
        block = timestamp.strftime("%Y-%m-%dT") + f"{(timestamp.hour // max(1, block_hours)) * max(1, block_hours):02d}" if timestamp else "unknown"
        key = _region_key(info[contact_id], block)
        regional = blocks.setdefault(key, float(rng.normal(0.0, 1.0)))
        # Correlation decays with distance from the first station in a region;
        # same-cell stations start at the requested ~0.7 value.
        same_region = [other for other in info.values() if _region_key(other, block) == key]
        reference = same_region[0] if same_region else info[contact_id]
        distance = _distance_km(info[contact_id], reference)
        rho = min(0.99, max(0.0, float(correlation) * math.exp(-distance / 300.0)))
        z = rho * regional + math.sqrt(max(0.0, 1.0 - rho * rho)) * float(rng.normal())
        q = min(0.999, max(0.001, _normal_cdf(z)))
        p10 = _forecast_value(forecast, "p10")
        p50 = _forecast_value(forecast, "p50")
        p90 = _forecast_value(forecast, "p90")
        # Reuse the domain's monotone inverse CDF contract.
        synthetic = CapacityForecast(contact_id, int(p10), int(p50), int(p90), 0.0, "trace", datetime.now().astimezone())
        outputs[contact_id] = max(0, int(round(interpolate_quantiles(synthetic, q))))
        trace_contacts[contact_id] = {"outage": False, "regional_key": key, "regional_factor": regional, "rho": rho, "z": z, "quantile": q}
    return RealisationTrace(outputs, metadata={"seed": int(seed), "correlation": float(correlation), "block_hours": int(block_hours), "regional_factors": blocks, "contacts": trace_contacts})


def sample_from_forecasts(contacts: list[Any], forecasts: Mapping[str, Any], stations: Mapping[str, Any] | None = None, seed: int = 1337) -> RealisationTrace:
    return sample_realisation(contacts, forecasts, stations=stations, seed=seed)

