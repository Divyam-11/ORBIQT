"""Historical weather and space-weather ingestion adapters."""

from __future__ import annotations

import json
import math
import re
import time as time_module
from datetime import date, datetime, time, timedelta, timezone
from pathlib import Path
from typing import Any, Iterable, Mapping, Sequence

import pandas as pd

from .catalog import BACKEND_DIR, SpaceWeatherConfig, StationConfig, _as_date, _safe_name
from .http import DEFAULT_TIMEOUT_SECONDS, cache_json, http_get, json_payload, read_cached_json


UTC = timezone.utc


def _parse_datetime_utc(value: str | date | datetime) -> datetime:
    if isinstance(value, datetime):
        result = value
    elif isinstance(value, date):
        result = datetime.combine(value, time.min)
    else:
        result = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    if result.tzinfo is None:
        return result.replace(tzinfo=UTC)
    return result.astimezone(UTC)


def _naive_utc_timestamp(value: Any) -> pd.Timestamp:
    timestamp = pd.Timestamp(value)
    if timestamp.tzinfo is not None:
        timestamp = timestamp.tz_convert("UTC").tz_localize(None)
    return timestamp


def _weather_cache_file(cache_dir: Path, station_id: str, start: date, end: date) -> Path:
    return cache_dir / f"{_safe_name(station_id)}_{start.isoformat()}_{end.isoformat()}.json"


def _weather_frame(payload: Mapping[str, Any], start: datetime, end_exclusive: datetime) -> pd.DataFrame:
    hourly = payload.get("hourly", {})
    if not isinstance(hourly, Mapping):
        return pd.DataFrame()
    times = hourly.get("time", [])
    if not times:
        return pd.DataFrame()
    values: dict[str, Any] = {
        "rain_rate_mmh": hourly.get("rain", hourly.get("precipitation", [])),
        "humidity": hourly.get("relative_humidity_2m", []),
        "cloud_cover": hourly.get("cloud_cover", []),
    }
    frame = pd.DataFrame({"time": times, **values})
    frame["time"] = pd.to_datetime(frame["time"], utc=True, errors="coerce")
    frame = frame.dropna(subset=["time"]).set_index("time").sort_index()
    frame.index = frame.index.tz_convert("UTC").tz_localize(None)
    for column in ("rain_rate_mmh", "humidity", "cloud_cover"):
        frame[column] = pd.to_numeric(frame[column], errors="coerce")
    frame = frame[~frame.index.duplicated(keep="last")]
    start_index = _naive_utc_timestamp(start)
    end_index = _naive_utc_timestamp(end_exclusive - timedelta(seconds=1))
    minute_index = pd.date_range(start_index.floor("min"), end_index.floor("min"), freq="min")
    if minute_index.empty:
        return pd.DataFrame()
    # Keep source observations just outside the requested window so a short
    # pass between hourly points is time-interpolated instead of being filled
    # with the first value inside the window.
    interpolation_index = frame.index.union(minute_index).sort_values()
    frame = frame.reindex(interpolation_index).interpolate(method="time").reindex(minute_index).ffill().bfill()
    frame["weather_source"] = "open_meteo"
    return frame


def _load_weather(
    station: StationConfig,
    start: datetime,
    end_exclusive: datetime,
    cache_dir: Path,
    timeout: int = DEFAULT_TIMEOUT_SECONDS,
) -> tuple[pd.DataFrame, str]:
    cache_path = _weather_cache_file(cache_dir, station.id, start.date(), (end_exclusive - timedelta(seconds=1)).date())
    payload = read_cached_json(cache_path)
    if payload is None:
        url = (
            "https://archive-api.open-meteo.com/v1/archive"
            f"?latitude={station.lat}&longitude={station.lon}"
            f"&start_date={start.date().isoformat()}&end_date={(end_exclusive - timedelta(seconds=1)).date().isoformat()}"
            "&hourly=rain,relative_humidity_2m,cloud_cover&timezone=UTC"
        )
        try:
            payload = json_payload(http_get(url, timeout))
            cache_json(cache_path, payload)
        except Exception:
            return pd.DataFrame(), "nominal_fallback"
    frame = _weather_frame(payload, start, end_exclusive)
    if frame.empty:
        return frame, "nominal_fallback"
    return frame, "open_meteo"


def get_historical_weather(
    lat: float,
    lon: float,
    start_date: str | date,
    end_date: str | date,
    *,
    cache_dir: str | Path | None = None,
    station_id: str = "station",
    timeout: int = DEFAULT_TIMEOUT_SECONDS,
) -> pd.DataFrame:
    """Return minute-interpolated Open-Meteo weather data."""

    station = StationConfig(station_id, float(lat), float(lon), 0.0, 0.0)
    start = _parse_datetime_utc(start_date)
    end_exclusive = _parse_datetime_utc(end_date) + timedelta(days=1)
    frame, _ = _load_weather(
        station,
        start,
        end_exclusive,
        Path(cache_dir) if cache_dir is not None else BACKEND_DIR / "data" / "weather_cache",
        timeout,
    )
    return frame.drop(columns=["weather_source"], errors="ignore")


def _payload_items(payload: Any) -> Iterable[Mapping[str, Any]]:
    if isinstance(payload, list):
        return [item for item in payload if isinstance(item, Mapping)]
    if isinstance(payload, Mapping):
        for key in ("data", "observations", "values"):
            if isinstance(payload.get(key), list):
                return [item for item in payload[key] if isinstance(item, Mapping)]
        return [payload]
    return []


def _item_value(item: Mapping[str, Any], keys: Sequence[str]) -> Any:
    normalised = {re.sub(r"[^a-z0-9]", "", str(key).lower()): value for key, value in item.items()}
    for key in keys:
        candidate = normalised.get(re.sub(r"[^a-z0-9]", "", key.lower()))
        if candidate is not None:
            return candidate
    return None


def _parse_space_series(payload: Any, value_keys: Sequence[str], start: date, end: date) -> pd.Series:
    rows: list[tuple[date, float]] = []
    for item in _payload_items(payload):
        timestamp_value = _item_value(item, ("time_tag", "time-tag", "time", "date"))
        value = _item_value(item, value_keys)
        if timestamp_value is None or value is None:
            continue
        try:
            parsed_timestamp = pd.Timestamp(timestamp_value)
            parsed_date = parsed_timestamp.date()
            parsed_value = float(value)
        except (TypeError, ValueError):
            continue
        if not math.isfinite(parsed_value) or parsed_value < 0 or not (start <= parsed_date <= end):
            continue
        rows.append((parsed_date, parsed_value))
    if not rows:
        return pd.Series(dtype=float)
    return pd.DataFrame(rows, columns=["date", "value"]).groupby("date")["value"].mean().sort_index()


def _space_weather_cache_file(cache_dir: Path, prefix: str, start: date, end: date) -> Path:
    return cache_dir / f"{prefix}_{start.isoformat()}_{end.isoformat()}.json"


def _historical_space_weather_cache_file(cache_dir: Path, start: date, end: date) -> Path:
    return cache_dir / f"gfz_kp_f107_{start.isoformat()}_{end.isoformat()}.txt"


def _load_space_weather(
    start: date,
    end: date,
    config: SpaceWeatherConfig,
    cache_dir: Path,
    timeout: int = DEFAULT_TIMEOUT_SECONDS,
    cache_max_age_seconds: float | None = None,
) -> pd.DataFrame:
    f107_path = _space_weather_cache_file(cache_dir, "f107", start, end)
    kp_path = _space_weather_cache_file(cache_dir, "kp", start, end)
    cache_provenance: dict[str, str] = {}

    def read_cache_if_fresh(name: str, path: Path) -> Any | None:
        if cache_max_age_seconds is not None:
            try:
                age_seconds = max(0.0, time_module.time() - path.stat().st_mtime)
            except OSError:
                cache_provenance[name] = "missing"
                return None
            if age_seconds > float(cache_max_age_seconds):
                cache_provenance[name] = "expired_cache_ignored"
                return None
        payload = read_cached_json(path)
        cache_provenance[name] = "fresh_cache" if payload is not None else "invalid_cache"
        return payload

    f107_payload = read_cache_if_fresh("f107", f107_path)
    kp_payload = read_cache_if_fresh("kp", kp_path)

    if f107_payload is None:
        try:
            f107_payload = json_payload(http_get(config.f107_url, timeout))
            cache_json(f107_path, f107_payload)
            cache_provenance["f107"] = "provider"
        except Exception:
            f107_payload = None
            cache_provenance.setdefault("f107", "unavailable")
    if kp_payload is None:
        try:
            kp_payload = json_payload(http_get(config.kp_url, timeout))
            cache_json(kp_path, kp_payload)
            cache_provenance["kp"] = "provider"
        except Exception:
            kp_payload = None
            cache_provenance.setdefault("kp", "unavailable")

    f107 = _parse_space_series(f107_payload, ("flux", "f107", "f10.7", "f10_7"), start, end) if f107_payload is not None else pd.Series(dtype=float)
    kp = _parse_space_series(kp_payload, ("Kp", "kp_index", "estimated_kp", "kp"), start, end) if kp_payload is not None else pd.Series(dtype=float)
    all_days = sorted(set(f107.index).union(kp.index))
    if not all_days:
        frame = pd.DataFrame(columns=["f107_flux", "k_index", "space_weather_source"])
        frame.attrs["cache_provenance"] = cache_provenance
        return frame
    frame = pd.DataFrame(index=pd.Index(all_days, name="date"))
    frame["f107_flux"] = f107.reindex(frame.index)
    frame["k_index"] = kp.reindex(frame.index)
    sources: list[str] = []
    for _, row in frame.iterrows():
        has_f107 = pd.notna(row["f107_flux"])
        has_kp = pd.notna(row["k_index"])
        if has_f107 and has_kp:
            sources.append("noaa_swpc")
        elif has_f107:
            sources.append("noaa_swpc_f107_only")
        else:
            sources.append("noaa_swpc_kp_only")
    frame["space_weather_source"] = sources
    frame.attrs["cache_provenance"] = cache_provenance
    return frame


def fetch_historical_space_weather(
    start_date: str | date | None = None,
    end_date: str | date | None = None,
    *,
    cache_dir: str | Path | None = None,
    config: SpaceWeatherConfig | None = None,
    timeout: int = DEFAULT_TIMEOUT_SECONDS,
) -> pd.DataFrame:
    """Fetch and aggregate NOAA SWPC F10.7 and planetary Kp by UTC date."""

    end = _as_date(end_date or datetime.now(UTC).date(), "end_date")
    start = _as_date(start_date or (end - timedelta(days=30)), "start_date")
    return _load_space_weather(
        start,
        end,
        config or SpaceWeatherConfig(),
        Path(cache_dir) if cache_dir is not None else BACKEND_DIR / "data" / "space_weather_cache",
        timeout,
    )


def _parse_gfz_kp_f107(text: str, start: date, end: date) -> pd.DataFrame:
    """Parse GFZ's 3-hourly Kp and observed daily F10.7 history.

    The published file has eight Kp bands per UTC day followed by observed
    F10.7.  F10.7 is repeated for each band and Kp is held step-wise at its
    native three-hour cadence; no interpolation is performed.
    """

    rows: list[dict[str, Any]] = []
    for raw_line in text.splitlines():
        fields = raw_line.split()
        if len(fields) < 28:
            continue
        try:
            parsed_date = date(int(fields[0]), int(fields[1]), int(fields[2]))
        except (TypeError, ValueError):
            continue
        if not (start <= parsed_date <= end):
            continue
        try:
            f107_value = float(fields[25])
        except (TypeError, ValueError):
            f107_value = float("nan")
        for band in range(8):
            try:
                kp_value = float(fields[7 + band])
            except (TypeError, ValueError):
                kp_value = float("nan")
            timestamp = pd.Timestamp(datetime.combine(parsed_date, time.min) + timedelta(hours=3 * band))
            rows.append(
                {
                    "timestamp": timestamp,
                    "f107_flux": f107_value if math.isfinite(f107_value) and f107_value >= 0 else float("nan"),
                    "k_index": kp_value if math.isfinite(kp_value) and kp_value >= 0 else float("nan"),
                    "space_weather_source": "gfz_kp_f107",
                }
            )
    if not rows:
        return pd.DataFrame(columns=["f107_flux", "k_index", "space_weather_source"])
    frame = pd.DataFrame(rows).set_index("timestamp").sort_index()
    frame = frame[~frame.index.duplicated(keep="last")]
    missing_f107 = frame["f107_flux"].isna()
    # GFZ marks an occasional day without an observed solar-flux measurement
    # as -1.  Carry the nearest real daily observation rather than injecting
    # the nominal training mean; the source label remains explicit.
    frame["f107_flux"] = frame["f107_flux"].ffill().bfill()
    frame.loc[missing_f107 & frame["f107_flux"].notna(), "space_weather_source"] = "gfz_kp_f107_carry_forward"
    return frame


def fetch_long_historical_space_weather(
    start_date: str | date,
    end_date: str | date,
    *,
    cache_dir: str | Path | None = None,
    config: SpaceWeatherConfig | None = None,
    timeout: int = DEFAULT_TIMEOUT_SECONDS,
) -> pd.DataFrame:
    """Fetch GFZ's long-history observed F10.7 plus 3-hourly Kp dataset."""

    start = _as_date(start_date, "start_date")
    end = _as_date(end_date, "end_date")
    if end < start:
        raise ValueError("end_date must not be before start_date")
    resolved_config = config or SpaceWeatherConfig()
    target_cache_dir = Path(cache_dir) if cache_dir is not None else BACKEND_DIR / "data" / "space_weather_cache"
    cache_path = _historical_space_weather_cache_file(target_cache_dir, start, end)
    try:
        raw_text = cache_path.read_text(encoding="utf-8")
    except OSError:
        try:
            raw_text = http_get(resolved_config.historical_url, timeout).text
            cache_path.parent.mkdir(parents=True, exist_ok=True)
            cache_path.write_text(raw_text, encoding="utf-8")
        except Exception as error:
            raise RuntimeError(
                f"Unable to obtain long-history F10.7/Kp data from {resolved_config.historical_url}"
            ) from error
    frame = _parse_gfz_kp_f107(raw_text, start, end)
    if frame.empty:
        raise RuntimeError(
            f"GFZ F10.7/Kp history contains no usable rows for {start.isoformat()} through {end.isoformat()}"
        )
    return frame
