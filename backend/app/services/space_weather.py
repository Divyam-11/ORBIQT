"""Runtime NOAA F10.7 and planetary Kp values with an explicit fallback."""

from __future__ import annotations

import math
from collections.abc import Mapping
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any

import pandas as pd

from ..config import Settings
from ..db import Database
from ..ingest.catalog import SpaceWeatherConfig
from ..ingest.environment import _load_space_weather
from ..utils import ensure_utc, utc_now


UTC = timezone.utc
SPACE_WEATHER_COLUMNS = ("f107_flux", "k_index")
LOOKBACK_DAYS = 14


class SpaceWeatherService:
    """Serve recent NOAA space-weather observations for runtime predictions.

    The shared NOAA parser selects the provider's published ``flux`` field for
    F10.7 (the reported 2800 MHz observation), rather than substituting a
    forecast or a derived solar index.

    NOAA publishes F10.7 observations several times per day but the value is
    used as a daily solar-flux observation here.  Planetary Kp is published in
    three-hour bands; this service deliberately holds the selected observation
    rather than interpolating it.  The short prediction window therefore gets
    dated real inputs without manufacturing values between Kp bands.
    """

    def __init__(
        self,
        db: Database,
        settings: Settings,
        *,
        config: SpaceWeatherConfig | None = None,
        cache_dir: str | Path | None = None,
    ) -> None:
        self.db = db
        self.settings = settings
        self.config = config or SpaceWeatherConfig()
        configured_cache_dir = cache_dir or getattr(
            settings,
            "space_weather_cache_dir",
            Path(__file__).resolve().parents[2] / "data" / "space_weather_cache",
        )
        self.cache_dir = Path(configured_cache_dir)
        self.cache_max_age_seconds = max(
            1.0,
            float(getattr(settings, "space_weather_cache_max_age_hours", 3.0)) * 3600.0,
        )
        self._frame_cache: tuple[date, date, pd.DataFrame, datetime] | None = None
        self._series_cache: dict[
            tuple[str, str], tuple[dict[str, dict[str, float]], dict[str, Any]]
        ] = {}
        self._current_cache: tuple[dict[str, float], dict[str, Any], datetime] | None = None

    @staticmethod
    def _minute(value: datetime) -> datetime:
        return ensure_utc(value).replace(second=0, microsecond=0)

    @staticmethod
    def _as_date(value: date | datetime) -> date:
        if isinstance(value, datetime):
            return ensure_utc(value).date()
        return value

    def _query_window(self, start: datetime, end: datetime) -> tuple[date, date]:
        start_date = self._as_date(start)
        end_date = self._as_date(end)
        if end_date < start_date:
            raise ValueError("Space-weather series end must not precede start")
        # The provider's current Kp product can lag the wall clock.  Include a
        # short recent window so runtime can use the latest observation at or
        # before the requested prediction date instead of falsely falling back.
        return start_date - timedelta(days=LOOKBACK_DAYS), end_date

    def _load_frame(self, start: datetime, end: datetime) -> tuple[pd.DataFrame, datetime]:
        window_start, window_end = self._query_window(start, end)
        now = utc_now()
        cached = self._frame_cache
        if cached is not None:
            cached_start, cached_end, frame, loaded_at = cached
            age = max(0.0, (now - loaded_at).total_seconds())
            if cached_start <= window_start and cached_end >= window_end and age <= self.cache_max_age_seconds:
                return frame, loaded_at

        if getattr(self.settings, "live_weather_enabled", True):
            frame = _load_space_weather(
                window_start,
                window_end,
                self.config,
                self.cache_dir,
                cache_max_age_seconds=self.cache_max_age_seconds,
            )
        else:
            frame = pd.DataFrame(columns=[*SPACE_WEATHER_COLUMNS, "space_weather_source"])
        loaded_at = utc_now()
        self._frame_cache = (window_start, window_end, frame, loaded_at)
        return frame, loaded_at

    @staticmethod
    def _latest_component(
        frame: pd.DataFrame,
        column: str,
        target_date: date,
    ) -> tuple[float | None, date | None, str | None]:
        if frame.empty or column not in frame.columns:
            return None, None, None
        candidates: list[tuple[date, float, str | None]] = []
        for index, row in frame.iterrows():
            try:
                observation_date = pd.Timestamp(index).date()
                value = float(row[column])
            except (TypeError, ValueError, OverflowError):
                continue
            if observation_date > target_date or not math.isfinite(value):
                continue
            source = str(row.get("space_weather_source")) if pd.notna(row.get("space_weather_source")) else None
            candidates.append((observation_date, value, source))
        if not candidates:
            return None, None, None
        observation_date, value, source = max(candidates, key=lambda item: item[0])
        return value, observation_date, source

    def _values_for_date(
        self,
        frame: pd.DataFrame,
        target_date: date,
    ) -> tuple[dict[str, float], dict[str, Any]]:
        f107, f107_date, f107_source = self._latest_component(frame, "f107_flux", target_date)
        kp, kp_date, kp_source = self._latest_component(frame, "k_index", target_date)
        has_f107 = f107 is not None
        has_kp = kp is not None
        if f107 is None:
            f107 = float(self.settings.nominal_f107_flux)
        if kp is None:
            kp = float(self.settings.nominal_k_index)

        if has_f107 and has_kp:
            source_detail = "noaa_swpc"
        elif has_f107:
            source_detail = "noaa_swpc_f107_only+nominal_fallback_kp"
        elif has_kp:
            source_detail = "noaa_swpc_kp_only+nominal_fallback_f107"
        else:
            source_detail = "nominal_fallback"
        observation_dates = [item for item in (f107_date, kp_date) if item is not None]
        observation_date = max(observation_dates).isoformat() if observation_dates else None
        cache_provenance = getattr(frame, "attrs", {}).get("cache_provenance", {})
        return (
            {"f107_flux": float(f107), "k_index": float(kp)},
            {
                "source": "noaa_swpc" if has_f107 or has_kp else "nominal_fallback",
                "source_detail": source_detail,
                "observation_date": observation_date,
                "f107_observation_date": f107_date.isoformat() if f107_date else None,
                "k_index_observation_date": kp_date.isoformat() if kp_date else None,
                "f107_source": f107_source or "nominal_fallback",
                "k_index_source": kp_source or "nominal_fallback",
                "degraded": not (has_f107 and has_kp),
                "cache_provenance": dict(cache_provenance),
            },
        )

    @staticmethod
    def _provenance(details: Mapping[str, Any], retrieved_at: datetime) -> dict[str, Any]:
        return {
            "source": str(details.get("source", "nominal_fallback")),
            "retrieved_at": ensure_utc(retrieved_at).isoformat(),
            "observation_date": details.get("observation_date"),
            "degraded": bool(details.get("degraded", True)),
            # Keep partial-feed distinctions visible without violating the
            # stable top-level source contract used by API clients.
            "source_detail": str(details.get("source_detail", "nominal_fallback")),
            "f107_observation_date": details.get("f107_observation_date"),
            "k_index_observation_date": details.get("k_index_observation_date"),
            "f107_source": details.get("f107_source", "nominal_fallback"),
            "k_index_source": details.get("k_index_source", "nominal_fallback"),
            "cache_provenance": dict(details.get("cache_provenance", {})),
        }

    def current(self) -> tuple[dict[str, float], dict[str, Any]]:
        """Return the latest usable F10.7 and Kp values plus provenance."""

        now = utc_now()
        if self._current_cache is not None:
            values, provenance, expires_at = self._current_cache
            if now < expires_at:
                return values, provenance
        frame, retrieved_at = self._load_frame(now, now)
        values, details = self._values_for_date(frame, now.date())
        provenance = self._provenance(details, retrieved_at)
        self._current_cache = (
            values,
            provenance,
            now + timedelta(seconds=self.cache_max_age_seconds),
        )
        return values, provenance

    def series_for(
        self,
        start: datetime,
        end: datetime,
    ) -> tuple[dict[str, dict[str, float]], dict[str, Any]]:
        """Return step-held space-weather values across a pass.

        F10.7 is held by observation date.  Kp is also held step-wise: no
        linear interpolation is performed across its three-hour index bands.
        """

        start_min = self._minute(start)
        end_min = self._minute(end)
        if end_min < start_min:
            raise ValueError("Space-weather series end must not precede start")
        series_key = (start_min.isoformat(), end_min.isoformat())
        cached = self._series_cache.get(series_key)
        if cached is not None:
            return cached

        frame, retrieved_at = self._load_frame(start_min, end_min)
        values: dict[str, dict[str, float]] = {}
        details_by_date: dict[date, dict[str, Any]] = {}
        current = start_min
        while current <= end_min:
            current_date = current.date()
            day_values, details = self._values_for_date(frame, current_date)
            values[current.isoformat()] = day_values
            details_by_date[current_date] = details
            current += timedelta(minutes=1)

        # A normal pass remains within one UTC date.  If a requested window
        # crosses midnight, preserve the first day's stable provenance and
        # expose all dates used as an audit detail.
        first_details = details_by_date[start_min.date()]
        provenance = self._provenance(first_details, retrieved_at)
        provenance["valid_from"] = start_min.isoformat()
        provenance["valid_until"] = end_min.isoformat()
        provenance["observation_dates"] = sorted(
            {
                detail["observation_date"]
                for detail in details_by_date.values()
                if detail.get("observation_date") is not None
            }
        )
        result = (values, provenance)
        self._series_cache[series_key] = result
        return result
