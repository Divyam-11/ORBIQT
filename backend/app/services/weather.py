"""Weather snapshots with an auditable offline fallback."""

from __future__ import annotations

from datetime import datetime, timedelta
from typing import Any

import requests

from ..config import Settings
from ..db import Database
from ..utils import utc_now


class WeatherService:
    def __init__(self, db: Database, settings: Settings) -> None:
        self.db = db
        self.settings = settings
        self._cache: dict[tuple[str, str], dict[str, Any]] = {}

    def snapshot_for(self, station: dict[str, Any], valid_time: datetime) -> dict[str, Any]:
        key = (str(station["id"]), valid_time.replace(second=0, microsecond=0).isoformat())
        if key in self._cache:
            return self._cache[key]
        result = {
            "rain_rate_mmh": 0.0,
            "humidity": 50.0,
            "cloud_cover": 12.0,
            "temperature": 25.0,
            "source": "nominal_offline_fallback",
            "issued_at": utc_now().isoformat(),
            "valid_time": valid_time.isoformat(),
        }
        if self.settings.live_weather_enabled:
            try:
                result = self._fetch_open_meteo(station, valid_time)
            except (requests.RequestException, KeyError, TypeError, ValueError):
                pass
        self._cache[key] = result
        self.db.execute(
            "INSERT OR IGNORE INTO weather_snapshots(station_id,issue_time,valid_time,features_json) VALUES(?,?,?,?)",
            (
                station["id"],
                str(result["issued_at"]),
                str(result["valid_time"]),
                self.db.dumps(result),
            ),
        )
        return result

    def _fetch_open_meteo(self, station: dict[str, Any], valid_time: datetime) -> dict[str, Any]:
        response = requests.get(
            "https://api.open-meteo.com/v1/forecast",
            params={
                "latitude": station["lat"],
                "longitude": station["lon"],
                "hourly": "rain,relative_humidity_2m,cloud_cover,temperature_2m",
                "forecast_days": 2,
                "timezone": "UTC",
            },
            timeout=5,
        )
        response.raise_for_status()
        hourly = response.json()["hourly"]
        times = [datetime.fromisoformat(item).replace(tzinfo=valid_time.tzinfo) for item in hourly["time"]]
        closest = min(range(len(times)), key=lambda index: abs((times[index] - valid_time).total_seconds()))
        return {
            "rain_rate_mmh": float(hourly["rain"][closest] or 0.0),
            "humidity": float(hourly["relative_humidity_2m"][closest] or 50.0),
            "cloud_cover": float(hourly["cloud_cover"][closest] or 0.0),
            "temperature": float(hourly.get("temperature_2m", [25.0])[closest] or 25.0),
            "source": "open-meteo forecast",
            "issued_at": utc_now().isoformat(),
            "valid_time": valid_time.isoformat(),
        }

    def refresh(self, station: dict[str, Any], start: datetime, hours: int = 48) -> int:
        count = 0
        for offset in range(0, hours + 1):
            self.snapshot_for(station, start + timedelta(hours=offset))
            count += 1
        return count

