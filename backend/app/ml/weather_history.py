"""Cached historical weather joins for measured observations.

The archive client is opt-in.  Dataset builds therefore remain deterministic
and offline by default, while a live build can fill the same canonical fields
from Open-Meteo ERA5-backed hourly observations.
"""

from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Callable, Mapping

import requests


CANONICAL_DEFAULTS: dict[str, float] = {
    "precip_mm_h": 0.0,
    "cloud_cover_pct": 12.0,
    "relative_humidity_pct": 50.0,
    "temperature_c": 25.0,
    "wind_speed_m_s": 0.0,
    "integrated_water_vapour": 0.0,
}


def _as_utc(value: datetime) -> datetime:
    return value.replace(tzinfo=timezone.utc) if value.tzinfo is None else value.astimezone(timezone.utc)


def _first(mapping: Mapping[str, Any], names: tuple[str, ...], default: Any = None) -> Any:
    for name in names:
        if name in mapping and mapping[name] is not None:
            return mapping[name]
    return default


class HistoricalWeatherService:
    def __init__(self, cache_path: str | Path | None = None, enabled: bool = False, timeout: float = 10.0, fetcher: Callable[..., Any] | None = None) -> None:
        self.enabled = bool(enabled)
        self.timeout = float(timeout)
        self.fetcher = fetcher or requests.get
        self.cache_path = Path(cache_path) if cache_path else None
        self._cache: dict[str, list[dict[str, Any]]] = {}
        if self.cache_path and self.cache_path.exists():
            try:
                decoded = json.loads(self.cache_path.read_text(encoding="utf-8"))
                if isinstance(decoded, dict):
                    self._cache = {str(key): list(value) for key, value in decoded.items() if isinstance(value, list)}
            except (OSError, ValueError, TypeError):
                self._cache = {}

    @staticmethod
    def cache_key(lat: float, lon: float, date: datetime | str) -> str:
        if isinstance(date, datetime):
            day = _as_utc(date).date().isoformat()
        else:
            day = str(date)[:10]
        return f"{round(float(lat), 2):.2f},{round(float(lon), 2):.2f},{day}"

    def _persist(self) -> None:
        if not self.cache_path:
            return
        self.cache_path.parent.mkdir(parents=True, exist_ok=True)
        self.cache_path.write_text(json.dumps(self._cache, separators=(",", ":")), encoding="utf-8")

    def _fallback(self, valid_time: datetime, source: str = "nominal_offline_fallback") -> dict[str, Any]:
        result: dict[str, Any] = dict(CANONICAL_DEFAULTS)
        result.update({"source": source, "valid_time": _as_utc(valid_time).isoformat()})
        # Service aliases keep this object directly usable by the existing
        # forecaster/link-budget path.
        result.update({"rain_rate_mmh": result["precip_mm_h"], "humidity": result["relative_humidity_pct"], "cloud_cover": result["cloud_cover_pct"], "temperature": result["temperature_c"]})
        return result

    def fetch_day(self, lat: float, lon: float, date: datetime | str) -> list[dict[str, Any]]:
        key = self.cache_key(lat, lon, date)
        if key in self._cache:
            return self._cache[key]
        day = key.rsplit(",", 1)[-1]
        if not self.enabled:
            self._cache[key] = []
            return []
        try:
            response = self.fetcher(
                "https://archive-api.open-meteo.com/v1/archive",
                params={
                    "latitude": round(float(lat), 2),
                    "longitude": round(float(lon), 2),
                    "start_date": day,
                    "end_date": day,
                    # Keep this list to fields supported by the archive API;
                    # aliases are handled when the response is normalised.
                    "hourly": "precipitation,cloud_cover,relative_humidity_2m,temperature_2m,windspeed_10m",
                    "timezone": "UTC",
                },
                timeout=self.timeout,
            )
            response.raise_for_status()
            payload = response.json()
            hourly = payload.get("hourly", {})
            times = hourly.get("time", [])
            records: list[dict[str, Any]] = []
            for index, raw_time in enumerate(times):
                stamp = datetime.fromisoformat(str(raw_time).replace("Z", "+00:00"))
                if stamp.tzinfo is None:
                    stamp = stamp.replace(tzinfo=timezone.utc)
                def value(names: tuple[str, ...], default: float) -> float:
                    values = next((hourly[name] for name in names if name in hourly), None)
                    try:
                        item = values[index] if values is not None and index < len(values) else default
                        return float(item if item is not None else default)
                    except (TypeError, ValueError):
                        return default
                record = {
                    "valid_time": stamp.astimezone(timezone.utc).isoformat(),
                    "precip_mm_h": value(("precipitation", "rain"), 0.0),
                    "cloud_cover_pct": value(("cloud_cover", "cloudcover"), 12.0),
                    "relative_humidity_pct": value(("relative_humidity_2m",), 50.0),
                    "temperature_c": value(("temperature_2m",), 25.0),
                    "wind_speed_m_s": value(("wind_speed_10m", "windspeed_10m"), 0.0),
                    "integrated_water_vapour": value(("vapour_pressure_deficit",), 0.0),
                    "source": "open-meteo archive",
                }
                record.update({"rain_rate_mmh": record["precip_mm_h"], "humidity": record["relative_humidity_pct"], "cloud_cover": record["cloud_cover_pct"], "temperature": record["temperature_c"]})
                records.append(record)
            self._cache[key] = records
            self._persist()
            return records
        except (requests.RequestException, ValueError, TypeError, KeyError, AttributeError):
            self._cache[key] = []
            return []

    def at(self, lat: float, lon: float, valid_time: datetime) -> dict[str, Any]:
        valid_time = _as_utc(valid_time)
        records = self.fetch_day(lat, lon, valid_time)
        if not records:
            return self._fallback(valid_time)
        parsed: list[tuple[datetime, dict[str, Any]]] = []
        for record in records:
            try:
                stamp = datetime.fromisoformat(str(record["valid_time"]).replace("Z", "+00:00"))
                parsed.append((_as_utc(stamp), record))
            except (KeyError, TypeError, ValueError):
                continue
        if not parsed:
            return self._fallback(valid_time)
        parsed.sort(key=lambda item: item[0])
        if valid_time <= parsed[0][0]:
            chosen = dict(parsed[0][1])
        elif valid_time >= parsed[-1][0]:
            chosen = dict(parsed[-1][1])
        else:
            right_index = next(index for index, item in enumerate(parsed) if item[0] >= valid_time)
            left_time, left = parsed[right_index - 1]
            right_time, right = parsed[right_index]
            fraction = (valid_time - left_time).total_seconds() / max(1.0, (right_time - left_time).total_seconds())
            chosen = dict(left)
            for key in CANONICAL_DEFAULTS:
                try:
                    chosen[key] = float(left.get(key, CANONICAL_DEFAULTS[key])) + fraction * (float(right.get(key, CANONICAL_DEFAULTS[key])) - float(left.get(key, CANONICAL_DEFAULTS[key])))
                except (TypeError, ValueError):
                    chosen[key] = CANONICAL_DEFAULTS[key]
        chosen["valid_time"] = valid_time.isoformat()
        chosen.setdefault("source", "open-meteo archive")
        chosen.update({"rain_rate_mmh": chosen.get("precip_mm_h", 0.0), "humidity": chosen.get("relative_humidity_pct", 50.0), "cloud_cover": chosen.get("cloud_cover_pct", 12.0), "temperature": chosen.get("temperature_c", 25.0)})
        return chosen

    def snapshot_for(self, station: Mapping[str, Any], valid_time: datetime) -> dict[str, Any]:
        return self.at(float(station.get("lat", 0.0)), float(station.get("lon", 0.0)), valid_time)

    def clear(self) -> None:
        self._cache.clear()
        self._persist()
