"""Runtime weather snapshots with an auditable offline fallback."""

from __future__ import annotations

from collections.abc import Mapping
from datetime import datetime, timedelta, timezone
from typing import Any

import pandas as pd
import requests

from ..config import Settings
from ..db import Database
from ..ingest.catalog import StationConfig
from ..ingest.environment import _weather_frame
from ..utils import ensure_utc, utc_now


UTC = timezone.utc
FORECAST_URL = "https://api.open-meteo.com/v1/forecast"
WEATHER_COLUMNS = ("rain_rate_mmh", "humidity", "cloud_cover")


class WeatherService:
    def __init__(self, db: Database, settings: Settings) -> None:
        self.db = db
        self.settings = settings
        self._cache: dict[tuple[str, str], dict[str, Any]] = {}
        self._series_cache: dict[
            tuple[str, str, str], tuple[dict[str, dict[str, float]], dict[str, Any]]
        ] = {}
        self.last_refresh_provenance: dict[str, Any] | None = None

    @staticmethod
    def _station_value(station: StationConfig | Mapping[str, Any], key: str) -> Any:
        if isinstance(station, Mapping):
            return station[key]
        return getattr(station, key)

    @classmethod
    def _station_id(cls, station: StationConfig | Mapping[str, Any]) -> str:
        return str(cls._station_value(station, "id"))

    @classmethod
    def _station_params(
        cls,
        station: StationConfig | Mapping[str, Any],
        start: datetime,
        end: datetime,
    ) -> dict[str, str | float]:
        return {
            "latitude": float(cls._station_value(station, "lat")),
            "longitude": float(cls._station_value(station, "lon")),
            "start_date": start.date().isoformat(),
            "end_date": end.date().isoformat(),
            "hourly": "rain,relative_humidity_2m,cloud_cover,temperature_2m",
            "timezone": "UTC",
        }

    @staticmethod
    def _minute(value: datetime) -> datetime:
        return ensure_utc(value).replace(second=0, microsecond=0)

    @staticmethod
    def _valid_time(value: Any) -> datetime:
        if isinstance(value, datetime):
            return ensure_utc(value)
        return ensure_utc(datetime.fromisoformat(str(value).replace("Z", "+00:00")))

    @classmethod
    def _key(cls, station: StationConfig | Mapping[str, Any], valid_time: datetime) -> tuple[str, str]:
        return cls._station_id(station), cls._minute(valid_time).isoformat()

    def _fallback_snapshot(
        self,
        station: StationConfig | Mapping[str, Any],
        valid_time: datetime,
        *,
        retrieved_at: datetime | None = None,
    ) -> dict[str, Any]:
        valid = self._minute(valid_time)
        retrieved = ensure_utc(retrieved_at or utc_now()).isoformat()
        return {
            "rain_rate_mmh": float(self.settings.nominal_rain_rate_mmh),
            "humidity": float(self.settings.nominal_humidity),
            "cloud_cover": float(self.settings.nominal_cloud_cover),
            "temperature": 25.0,
            "source": "nominal_fallback",
            "retrieved_at": retrieved,
            # Keep the old field as a compatibility alias for clients that
            # already consume it, while retrieved_at is the canonical field.
            "issued_at": retrieved,
            "valid_time": valid.isoformat(),
            "station_id": self._station_id(station),
            "degraded": True,
        }

    def _persist_snapshot(self, station_id: str, snapshot: Mapping[str, Any]) -> None:
        issue_time = str(snapshot.get("retrieved_at", snapshot.get("issued_at", utc_now().isoformat())))
        valid_time = str(snapshot["valid_time"])
        features_json = self.db.dumps(dict(snapshot))
        existing = self.db.query_one(
            "SELECT id FROM weather_snapshots WHERE station_id=? AND valid_time=? "
            "ORDER BY id DESC LIMIT 1",
            (station_id, valid_time),
        )
        if existing is not None:
            self.db.execute(
                "UPDATE weather_snapshots SET issue_time=?,features_json=? WHERE id=?",
                (issue_time, features_json, int(existing["id"])),
            )
            return
        self.db.execute(
            "INSERT INTO weather_snapshots(station_id,issue_time,valid_time,features_json) VALUES(?,?,?,?)",
            (station_id, issue_time, valid_time, features_json),
        )

    def snapshot_for(
        self,
        station: StationConfig | Mapping[str, Any],
        valid_time: datetime,
    ) -> dict[str, Any]:
        """Return weather for one instant, using one forecast lookup at most."""

        valid = self._minute(valid_time)
        key = self._key(station, valid)
        if key in self._cache:
            return self._cache[key]

        result: dict[str, Any]
        if self.settings.live_weather_enabled:
            try:
                result = self._fetch_open_meteo(station, valid)
            except Exception:
                result = self._fallback_snapshot(station, valid)
        else:
            result = self._fallback_snapshot(station, valid)
        self._cache[key] = result
        self._persist_snapshot(key[0], result)
        return result

    def _fetch_open_meteo(
        self,
        station: StationConfig | Mapping[str, Any],
        valid_time: datetime,
    ) -> dict[str, Any]:
        valid = self._minute(valid_time)
        response = requests.get(
            FORECAST_URL,
            params=self._station_params(station, valid, valid),
            timeout=5,
        )
        response.raise_for_status()
        payload = response.json()
        hourly = payload["hourly"]
        if not isinstance(hourly, Mapping):
            raise ValueError("Open-Meteo response hourly data is malformed")
        times = hourly["time"]
        if not times:
            raise ValueError("Open-Meteo response contains no hourly timestamps")
        parsed_times = [self._valid_time(item) for item in times]
        closest = min(range(len(parsed_times)), key=lambda index: abs((parsed_times[index] - valid).total_seconds()))
        retrieved = utc_now().isoformat()
        return {
            "rain_rate_mmh": float(hourly["rain"][closest] or 0.0),
            "humidity": float(hourly["relative_humidity_2m"][closest] or self.settings.nominal_humidity),
            "cloud_cover": float(hourly["cloud_cover"][closest] or 0.0),
            "temperature": float(hourly.get("temperature_2m", [25.0])[closest] or 25.0),
            "source": "open_meteo_forecast",
            "retrieved_at": retrieved,
            "issued_at": retrieved,
            "valid_time": valid.isoformat(),
            "station_id": self._station_id(station),
            "degraded": False,
        }

    def _fetch_open_meteo_series(
        self,
        station: StationConfig | Mapping[str, Any],
        start: datetime,
        end: datetime,
    ) -> pd.DataFrame:
        start_min = self._minute(start)
        end_min = self._minute(end)
        response = requests.get(
            FORECAST_URL,
            params=self._station_params(station, start_min, end_min),
            timeout=5,
        )
        response.raise_for_status()
        payload = response.json()
        # _weather_frame owns the only minute interpolation implementation in
        # the project. Its end argument is exclusive, so add one minute to
        # retain the final pass sample.
        frame = _weather_frame(payload, start_min, end_min + timedelta(minutes=1))
        if frame.empty or any(column not in frame.columns for column in WEATHER_COLUMNS):
            raise ValueError("Open-Meteo response contains no usable weather series")
        if frame.loc[:, list(WEATHER_COLUMNS)].isna().any().any():
            raise ValueError("Open-Meteo response contains incomplete weather series")
        return frame

    def _series_provenance(
        self,
        station: StationConfig | Mapping[str, Any],
        start: datetime,
        end: datetime,
        *,
        source: str,
        retrieved_at: str,
        degraded: bool,
    ) -> dict[str, Any]:
        return {
            "source": source,
            "retrieved_at": retrieved_at,
            "valid_from": self._minute(start).isoformat(),
            "valid_until": self._minute(end).isoformat(),
            "station_id": self._station_id(station),
            "degraded": bool(degraded),
        }

    def series_for(
        self,
        station: StationConfig | Mapping[str, Any],
        start: datetime,
        end: datetime,
    ) -> tuple[dict[str, dict[str, float]], dict[str, Any]]:
        """Return one per-minute weather series and its provenance.

        Runtime prediction windows are limited to the upcoming pass (normally
        two hours), so the forecast API is the appropriate source.  The
        historical pipeline uses ERA5 reanalysis instead; that distribution
        gap is real but bounded for a two-hour forecast horizon and remains
        visible through the source/degraded fields rather than being claimed
        away.  It becomes a material concern at multi-day horizons, not here.
        """

        start_min = self._minute(start)
        end_min = self._minute(end)
        if end_min < start_min:
            raise ValueError("Weather series end must not precede start")
        station_id = self._station_id(station)
        series_key = (station_id, start_min.isoformat(), end_min.isoformat())
        cached_series = self._series_cache.get(series_key)
        if cached_series is not None:
            return cached_series

        retrieved_at = utc_now().isoformat()
        frame: pd.DataFrame | None = None
        source = "nominal_fallback"
        degraded = True
        if self.settings.live_weather_enabled:
            try:
                frame = self._fetch_open_meteo_series(station, start_min, end_min)
                source = "open_meteo_forecast"
                degraded = False
            except Exception:
                frame = None

        values: dict[str, dict[str, float]] = {}
        current = start_min
        while current <= end_min:
            key = current.isoformat()
            if frame is None:
                values[key] = {
                    "rain_rate_mmh": float(self.settings.nominal_rain_rate_mmh),
                    "humidity": float(self.settings.nominal_humidity),
                    "cloud_cover": float(self.settings.nominal_cloud_cover),
                }
            else:
                row = frame.loc[pd.Timestamp(current.replace(tzinfo=None))]
                values[key] = {
                    column: float(row[column]) for column in WEATHER_COLUMNS
                }
            snapshot = {
                **values[key],
                "source": source,
                "retrieved_at": retrieved_at,
                "issued_at": retrieved_at,
                "valid_time": key,
                "station_id": station_id,
                "degraded": degraded,
            }
            self._cache[(station_id, key)] = snapshot
            self._persist_snapshot(station_id, snapshot)
            current += timedelta(minutes=1)

        provenance = self._series_provenance(
            station,
            start_min,
            end_min,
            source=source,
            retrieved_at=retrieved_at,
            degraded=degraded,
        )
        result = (values, provenance)
        self._series_cache[series_key] = result
        return result

    def refresh(
        self,
        station: StationConfig | Mapping[str, Any],
        start: datetime,
        hours: int = 48,
    ) -> int:
        """Refresh a contiguous minute series with one provider request."""

        series, provenance = self.series_for(station, start, start + timedelta(hours=hours))
        self.last_refresh_provenance = dict(provenance)
        return len(series)
