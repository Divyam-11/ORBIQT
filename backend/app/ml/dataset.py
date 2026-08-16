"""Dataset contracts and deterministic D1 segment construction.

The service stores raw waterfall time bins in SQLite, but the residual model is
trained on one row per five-degree elevation segment.  Keeping that boundary
explicit prevents an apparently large, randomly split dataset from being a
few highly correlated satellite passes in disguise.

This module deliberately has no network or database side effects.  It accepts
plain mappings, which makes it usable by the SatNOGS harvester, fixture tests,
and the offline physics generator alike.
"""

from __future__ import annotations

import hashlib
import json
import math
import os
import subprocess
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable, Mapping

import numpy as np
import pandas as pd


DATASET_VERSION = "d1-segment-v1"
SEGMENT_DEGREES = 5

SEGMENT_SCHEMA = [
    # identity / grouping
    "row_id",
    "pass_id",
    "observation_id",
    "station_id",
    "satellite_norad",
    "segment_start_utc",
    "elevation_bin",
    # geometry
    "elevation_deg_median",
    "azimuth_deg_median",
    "slant_range_km_median",
    "range_rate_km_s_median",
    "is_ascending",
    "pass_max_elevation_deg",
    "tle_age_hours",
    # RF context
    "frequency_hz",
    "transmitter_type",
    "bandwidth_hz",
    # weather
    "precip_mm_h",
    "cloud_cover_pct",
    "relative_humidity_pct",
    "temperature_c",
    "wind_speed_m_s",
    "integrated_water_vapour",
    # station context
    "station_lat",
    "station_lon",
    "station_alt_m",
    "station_baseline_offset_db",
    "station_obs_count",
    # temporal
    "local_hour",
    "day_of_year",
    "utc_timestamp",
    # physics and labels
    "predicted_snr_db",
    "measured_snr_db",
    "residual_db",
    # quality
    "n_samples",
    "quality_flag",
    "gate_flags",
    "is_training_eligible",
    "extraction_source",
    "carrier_detect_fraction",
]

_ALIASES: dict[str, tuple[str, ...]] = {
    "timestamp": ("utc_timestamp", "segment_start_utc", "timestamp", "t", "time"),
    "observation_id": ("observation_id", "satnogs_obs_id", "obs_id", "id"),
    "pass_id": ("pass_id", "pass", "track_id"),
    "station_id": ("station_id", "station", "ground_station"),
    "satellite_norad": ("satellite_norad", "norad_id", "norad", "satellite_id"),
    "elevation": ("elevation_deg", "elevation", "elevation_deg_median"),
    "azimuth": ("azimuth_deg", "azimuth", "azimuth_deg_median"),
    "slant_range": ("slant_range_km", "range_km", "slant_range_km_median"),
    "range_rate": ("range_rate_km_s", "range_rate", "range_rate_km_s_median"),
    "frequency": ("frequency_hz", "freq_hz", "frequency"),
    "bandwidth": ("bandwidth_hz", "bandwidth"),
    "measured_snr": ("measured_snr_db", "snr_db", "snr"),
    "predicted_snr": ("predicted_snr_db", "physics_snr_db", "baseline_snr_db"),
    "precip": ("precip_mm_h", "rain_rate_mmh", "rain_rate_mm_h", "rain"),
    "cloud": ("cloud_cover_pct", "cloud_cover", "cloudcover"),
    "humidity": ("relative_humidity_pct", "humidity", "relative_humidity_2m"),
    "temperature": ("temperature_c", "temperature", "temperature_2m"),
    "wind": ("wind_speed_m_s", "wind_speed", "windspeed_10m"),
    "water_vapour": ("integrated_water_vapour", "integrated_water_vapor", "water_vapour"),
}


def _first(record: Mapping[str, Any], names: Iterable[str], default: Any = None) -> Any:
    for name in names:
        if name in record and record[name] is not None and record[name] != "":
            return record[name]
    return default


def _number(value: Any, default: float = 0.0) -> float:
    try:
        result = float(value)
        return result if math.isfinite(result) else default
    except (TypeError, ValueError):
        return default


def _optional_number(value: Any) -> float:
    try:
        result = float(value)
        return result if math.isfinite(result) else float("nan")
    except (TypeError, ValueError):
        return float("nan")


def _timestamp(value: Any) -> pd.Timestamp:
    if isinstance(value, pd.Timestamp):
        stamp = value
    else:
        stamp = pd.to_datetime(value, utc=True, errors="coerce")
    if pd.isna(stamp):
        return pd.Timestamp("1970-01-01T00:00:00Z")
    return stamp


def _station_value(station: Any, key: str, default: Any = None) -> Any:
    if isinstance(station, Mapping):
        return station.get(key, default)
    return default


def _normalise_record(record: Mapping[str, Any], index: int) -> dict[str, Any]:
    station = _first(record, ("station",), None)
    if not isinstance(station, Mapping):
        station = {}

    station_id = _first(record, _ALIASES["station_id"], _station_value(station, "id", "unknown"))
    if isinstance(station_id, Mapping):
        station_id = station_id.get("id", station_id.get("name", "unknown"))
    satellite_norad = int(_number(_first(record, _ALIASES["satellite_norad"], 0), 0))
    timestamp = _timestamp(_first(record, _ALIASES["timestamp"], None))
    observation_id = _first(record, _ALIASES["observation_id"], None)
    if isinstance(observation_id, Mapping):
        observation_id = observation_id.get("id")
    observation_id = str(observation_id) if observation_id is not None else f"row-{index}"
    pass_id = _first(record, _ALIASES["pass_id"], None)
    if pass_id is None:
        # This fallback keeps a CSV made from a single observation grouped
        # correctly, while still separating observations on different days.
        pass_id = f"{station_id}:{satellite_norad}:{observation_id}"

    elevation = _number(_first(record, _ALIASES["elevation"], 0.0))
    measured = _optional_number(_first(record, _ALIASES["measured_snr"], None))
    predicted = _optional_number(_first(record, _ALIASES["predicted_snr"], None))
    carrier_detected = _first(record, ("carrier_detected", "carrier_present"), None)
    if carrier_detected is None:
        carrier_detected = bool(np.isfinite(measured) and measured >= 3.0)
    elif isinstance(carrier_detected, str):
        carrier_detected = carrier_detected.strip().lower() in {"1", "true", "yes", "carrier", "good"}

    source = str(_first(record, ("extraction_source", "source"), "precomputed"))
    quality = str(_first(record, ("quality_flag", "quality", "status"), "GOOD")).strip()
    quality = quality or "GOOD"
    return {
        "timestamp": timestamp,
        "pass_id": str(pass_id),
        "observation_id": observation_id,
        "station_id": str(station_id),
        "satellite_norad": satellite_norad,
        "elevation_deg": elevation,
        "azimuth_deg": _number(_first(record, _ALIASES["azimuth"], 0.0)),
        "slant_range_km": _number(_first(record, _ALIASES["slant_range"], 0.0)),
        "range_rate_km_s": _number(_first(record, _ALIASES["range_rate"], 0.0)),
        "frequency_hz": _number(_first(record, _ALIASES["frequency"], 0.0)),
        "transmitter_type": str(_first(record, ("transmitter_type", "signal_type"), "unknown")),
        "bandwidth_hz": _number(_first(record, _ALIASES["bandwidth"], 0.0)),
        "precip_mm_h": _number(_first(record, _ALIASES["precip"], 0.0)),
        "cloud_cover_pct": _number(_first(record, _ALIASES["cloud"], 0.0)),
        "relative_humidity_pct": _number(_first(record, _ALIASES["humidity"], 50.0), 50.0),
        "temperature_c": _number(_first(record, _ALIASES["temperature"], 25.0), 25.0),
        "wind_speed_m_s": _number(_first(record, _ALIASES["wind"], 0.0)),
        "integrated_water_vapour": _number(_first(record, _ALIASES["water_vapour"], 0.0)),
        "station_lat": _number(_first(record, ("station_lat", "lat"), _station_value(station, "lat", 0.0))),
        "station_lon": _number(_first(record, ("station_lon", "lon"), _station_value(station, "lon", 0.0))),
        "station_alt_m": _number(_first(record, ("station_alt_m", "station_alt", "alt"), _station_value(station, "alt", 0.0))),
        "tle_age_hours": _number(_first(record, ("tle_age_hours",), 0.0)),
        "measured_snr_db": measured,
        "predicted_snr_db": predicted,
        "quality_flag": quality,
        "extraction_source": source,
        "carrier_detected": bool(carrier_detected),
        "carrier_detect_fraction": _optional_number(_first(record, ("carrier_detect_fraction",), None)),
        "noise_std_db": _number(_first(record, ("noise_std_db", "noise_std"), 0.0)),
        "edge_peak": bool(_first(record, ("edge_peak",), False)),
        "parse_suspect": bool(_first(record, ("parse_suspect",), False)),
        "station_obs_count": _number(_first(record, ("station_obs_count",), 0.0)),
        "pass_max_elevation_deg": _number(_first(record, ("pass_max_elevation_deg",), elevation)),
        "index": index,
    }


def _elevation_bin(elevation: float, segment_degrees: int) -> int:
    if not math.isfinite(elevation):
        return 0
    width = max(1, int(segment_degrees))
    # Labels are the lower edge of the segment, with the horizon represented
    # by 5 so the public schema remains 5, 10, ..., 90.
    return max(width, min(90, int(math.floor(max(0.0, elevation) / width) * width)))


def records_to_frame(records: Iterable[Mapping[str, Any]]) -> pd.DataFrame:
    """Return a normalised raw time-bin frame without aggregating it."""

    normalised = [_normalise_record(item, index) for index, item in enumerate(records)]
    if not normalised:
        return pd.DataFrame()
    frame = pd.DataFrame(normalised)
    station_counts = frame.groupby("station_id")["observation_id"].nunique()
    frame["station_obs_count"] = frame["station_obs_count"].where(frame["station_obs_count"] > 0, frame["station_id"].map(station_counts))
    return frame


def _safe_median(series: pd.Series, default: float = 0.0) -> float:
    values = pd.to_numeric(series, errors="coerce").dropna()
    return float(values.median()) if not values.empty else default


def aggregate_segments(records: Iterable[Mapping[str, Any]] | pd.DataFrame, segment_degrees: int = SEGMENT_DEGREES) -> pd.DataFrame:
    """Aggregate raw waterfall bins into leakage-resistant elevation segments."""

    raw = records.copy() if isinstance(records, pd.DataFrame) else records_to_frame(records)
    if raw.empty:
        return pd.DataFrame(columns=SEGMENT_SCHEMA)
    if not isinstance(raw.index, pd.RangeIndex):
        raw = raw.reset_index(drop=True)
    if "timestamp" not in raw:
        raw = records_to_frame(raw.to_dict("records"))
    raw["timestamp"] = raw["timestamp"].map(_timestamp)
    raw["elevation_bin"] = raw["elevation_deg"].map(lambda value: _elevation_bin(float(value), segment_degrees))
    raw["carrier_detect_fraction"] = pd.to_numeric(raw["carrier_detect_fraction"], errors="coerce")
    raw["carrier_detect_fraction"] = raw["carrier_detect_fraction"].fillna(raw["carrier_detected"].astype(float))
    raw["measured_snr_db"] = pd.to_numeric(raw["measured_snr_db"], errors="coerce")
    raw["predicted_snr_db"] = pd.to_numeric(raw["predicted_snr_db"], errors="coerce")
    raw["residual_db"] = raw["measured_snr_db"] - raw["predicted_snr_db"]

    group_columns = ["pass_id", "observation_id", "station_id", "satellite_norad", "elevation_bin"]
    station_counts = raw.groupby("station_id")["observation_id"].nunique().to_dict()
    output: list[dict[str, Any]] = []
    for group_key, group in raw.groupby(group_columns, dropna=False, sort=True):
        pass_id, observation_id, station_id, satellite_norad, elevation_bin = group_key
        ordered = group.sort_values("timestamp")
        timestamps = ordered["timestamp"].tolist()
        elevation_values = pd.to_numeric(group["elevation_deg"], errors="coerce").dropna().to_numpy(dtype=float)
        if len(elevation_values) >= 2:
            ascending = bool(elevation_values[-1] >= elevation_values[0])
        else:
            ascending = bool(_number(group.iloc[0].get("is_ascending", True), 1.0))
        quality_values = [str(value).strip() for value in group["quality_flag"].tolist() if str(value).strip()]
        extraction_values = [str(value).strip() for value in group["extraction_source"].tolist() if str(value).strip()]
        carrier_fraction = _safe_median(group["carrier_detect_fraction"], 0.0)
        measured = _safe_median(group["measured_snr_db"], float("nan"))
        predicted = _safe_median(group["predicted_snr_db"], float("nan"))
        residual = measured - predicted if math.isfinite(measured) and math.isfinite(predicted) else float("nan")
        start = timestamps[0] if timestamps else pd.Timestamp("1970-01-01T00:00:00Z")
        if not isinstance(start, pd.Timestamp):
            start = _timestamp(start)
        row_seed = f"{pass_id}|{observation_id}|{station_id}|{satellite_norad}|{elevation_bin}|{start.isoformat()}"
        row_id = hashlib.sha1(row_seed.encode("utf-8")).hexdigest()[:20]
        row = {
            "row_id": row_id,
            "pass_id": str(pass_id),
            "observation_id": str(observation_id),
            "station_id": str(station_id),
            "satellite_norad": int(_number(satellite_norad, 0)),
            "segment_start_utc": start.isoformat(),
            "elevation_bin": int(elevation_bin),
            "elevation_deg_median": _safe_median(group["elevation_deg"]),
            "azimuth_deg_median": _safe_median(group["azimuth_deg"]),
            "slant_range_km_median": _safe_median(group["slant_range_km"]),
            "range_rate_km_s_median": _safe_median(group["range_rate_km_s"]),
            "is_ascending": ascending,
            "pass_max_elevation_deg": max(_safe_median(group["pass_max_elevation_deg"]), float(group["elevation_deg"].max())),
            "tle_age_hours": _safe_median(group["tle_age_hours"]),
            "frequency_hz": _safe_median(group["frequency_hz"]),
            "transmitter_type": Counter([str(value) for value in group["transmitter_type"]]).most_common(1)[0][0] if len(group) else "unknown",
            "bandwidth_hz": _safe_median(group["bandwidth_hz"]),
            "precip_mm_h": _safe_median(group["precip_mm_h"]),
            "cloud_cover_pct": _safe_median(group["cloud_cover_pct"]),
            "relative_humidity_pct": _safe_median(group["relative_humidity_pct"], 50.0),
            "temperature_c": _safe_median(group["temperature_c"], 25.0),
            "wind_speed_m_s": _safe_median(group["wind_speed_m_s"]),
            "integrated_water_vapour": _safe_median(group["integrated_water_vapour"]),
            "station_lat": _safe_median(group["station_lat"]),
            "station_lon": _safe_median(group["station_lon"]),
            "station_alt_m": _safe_median(group["station_alt_m"]),
            "station_baseline_offset_db": float("nan"),
            "station_obs_count": int(max(station_counts.get(str(station_id), 0), _safe_median(group["station_obs_count"], 0.0))),
            "local_hour": int(start.hour),
            "day_of_year": int(start.dayofyear),
            "utc_timestamp": start.isoformat(),
            "predicted_snr_db": predicted,
            "measured_snr_db": measured,
            "residual_db": residual,
            "n_samples": int(len(group)),
            "quality_flag": "|".join(sorted(set(quality_values))) if quality_values else "GOOD",
            "gate_flags": "",
            "is_training_eligible": True,
            "extraction_source": Counter(extraction_values).most_common(1)[0][0] if extraction_values else "precomputed",
            "carrier_detect_fraction": carrier_fraction,
        }
        output.append(row)
    frame = pd.DataFrame(output)
    for column in SEGMENT_SCHEMA:
        if column not in frame:
            frame[column] = np.nan
    return frame[SEGMENT_SCHEMA]


def compute_station_offsets(frame: pd.DataFrame, minimum_rows: int = 10) -> dict[str, float]:
    """Compute station offsets from a training frame only.

    The restrictions mirror the plan: middle-of-pass, effectively clear,
    quality-good rows.  Callers should pass only their training split.
    """

    if frame.empty or "residual_db" not in frame or "station_id" not in frame:
        return {}
    work = frame.copy()
    for column, default in (("elevation_deg_median", 0.0), ("precip_mm_h", 0.0)):
        if column not in work:
            work[column] = default
    quality = work.get("quality_flag", pd.Series("GOOD", index=work.index)).astype(str).str.upper()
    eligible = (
        work["elevation_deg_median"].between(40, 60, inclusive="both")
        & (pd.to_numeric(work["precip_mm_h"], errors="coerce").fillna(0.0) < 0.1)
        & quality.eq("GOOD")
        & pd.to_numeric(work["residual_db"], errors="coerce").notna()
    )
    result: dict[str, float] = {}
    for station, group in work.loc[eligible].groupby("station_id"):
        if len(group) >= int(minimum_rows):
            result[str(station)] = float(pd.to_numeric(group["residual_db"], errors="coerce").median())
    return result


def apply_station_offsets(frame: pd.DataFrame, offsets: Mapping[str, float]) -> pd.DataFrame:
    result = frame.copy()
    result["station_baseline_offset_db"] = result["station_id"].map({str(k): float(v) for k, v in offsets.items()})
    return result


def coverage_matrix(frame: pd.DataFrame, minimum_good: int = 30) -> dict[str, Any]:
    """Return an auditable elevation × weather × day/night coverage matrix."""

    if frame.empty:
        return {"elevation_bins": ["5-25", "25-45", "45-65", "65-90"], "cells": {}, "minimum_good": minimum_good}
    work = frame.copy()
    eligible = work.get("is_training_eligible", pd.Series(True, index=work.index)).fillna(False).astype(bool)
    work = work.loc[eligible]
    work["precip_mm_h"] = pd.to_numeric(work["precip_mm_h"], errors="coerce").fillna(0.0)
    work["elevation_deg_median"] = pd.to_numeric(work["elevation_deg_median"], errors="coerce").fillna(0.0)
    work["local_hour"] = pd.to_numeric(work["local_hour"], errors="coerce").fillna(12)
    def elevation_cell(value: float) -> str:
        if value < 25:
            return "5-25"
        if value < 45:
            return "25-45"
        if value < 65:
            return "45-65"
        return "65-90"
    work["elevation_cell"] = work["elevation_deg_median"].map(elevation_cell)
    work["weather_cell"] = np.where(work["precip_mm_h"] > 0.5, "precip", "clear") + np.where(work["local_hour"].between(6, 17), "_day", "_night")
    cells: dict[str, dict[str, int]] = {}
    for weather_cell, group in work.groupby("weather_cell"):
        cells[str(weather_cell)] = {str(cell): int((group["elevation_cell"] == cell).sum()) for cell in ["5-25", "25-45", "45-65", "65-90"]}
    return {
        "elevation_bins": ["5-25", "25-45", "45-65", "65-90"],
        "weather_cells": ["clear_day", "clear_night", "precip_day", "precip_night"],
        "cells": cells,
        "minimum_good": int(minimum_good),
        "thin_cells": [f"{weather}:{elev}" for weather, values in cells.items() for elev, count in values.items() if count < minimum_good],
    }


def _json_safe(value: Any) -> Any:
    if isinstance(value, (np.integer,)):
        return int(value)
    if isinstance(value, (np.floating,)):
        return None if not np.isfinite(value) else float(value)
    if isinstance(value, (np.bool_,)):
        return bool(value)
    if isinstance(value, (datetime, pd.Timestamp)):
        return value.isoformat()
    if isinstance(value, float) and not math.isfinite(value):
        return None
    return value


def detect_generator_commit() -> str:
    explicit = os.getenv("ORBIQT_GENERATOR_COMMIT")
    if explicit:
        return explicit
    try:
        return subprocess.check_output(["git", "rev-parse", "--short", "HEAD"], stderr=subprocess.DEVNULL, text=True).strip() or "working-tree"
    except (OSError, subprocess.SubprocessError):
        return "working-tree"


def build_manifest(
    frame: pd.DataFrame,
    *,
    dataset_id: str,
    source: str,
    raw_timebins: int,
    date_range: tuple[str | None, str | None] | None = None,
    splits: Mapping[str, Any] | None = None,
    gate_breakdown: Mapping[str, int] | None = None,
    extraction_sources: Mapping[str, int] | None = None,
    extra: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    if source not in {"measured", "physics"}:
        raise ValueError("dataset source must be 'measured' or 'physics'")
    if not frame.empty and "station_id" in frame:
        if "station_obs_count" in frame:
            station_values = pd.to_numeric(frame["station_obs_count"], errors="coerce").fillna(0).groupby(frame["station_id"]).max()
            stations = station_values.to_dict()
        else:
            stations = frame["station_id"].value_counts().to_dict()
    else:
        stations = {}
    satellites = frame["satellite_norad"].value_counts().to_dict() if not frame.empty and "satellite_norad" in frame else {}
    timestamps = pd.to_datetime(frame.get("utc_timestamp", pd.Series(dtype=str)), utc=True, errors="coerce").dropna() if not frame.empty else pd.Series(dtype="datetime64[ns, UTC]")
    detected_start = timestamps.min().isoformat() if not timestamps.empty else None
    detected_end = timestamps.max().isoformat() if not timestamps.empty else None
    manifest: dict[str, Any] = {
        "dataset_version": DATASET_VERSION,
        "dataset_id": dataset_id,
        "built_at": datetime.now(timezone.utc).isoformat(),
        "generator_commit": detect_generator_commit(),
        "source": source,
        "date_range": list((date_range if date_range and any(value is not None for value in date_range) else (detected_start, detected_end))),
        "satellites": {str(key): int(value) for key, value in satellites.items()},
        "stations": {
            "count": len(stations),
            "min_obs": int(min(stations.values())) if stations else 0,
            "max_obs": int(max(stations.values())) if stations else 0,
        },
        "rows": {
            "raw_timebins": int(raw_timebins),
            "segments": int(len(frame)),
            "gated_good": int(frame.get("is_training_eligible", pd.Series(dtype=bool)).fillna(False).sum()) if not frame.empty else 0,
        },
        "gate_breakdown": {str(key): int(value) for key, value in (gate_breakdown or {}).items()},
        "extraction_sources": {str(key): int(value) for key, value in (extraction_sources or {}).items()},
        "coverage_matrix": coverage_matrix(frame),
        "splits": dict(splits or {}),
    }
    if extra:
        manifest.update({str(key): _json_safe(value) for key, value in extra.items()})
    return manifest


def write_dataset_artifacts(frame: pd.DataFrame, output_dir: str | Path, manifest: Mapping[str, Any], filename: str = "segments") -> dict[str, Any]:
    """Write CSV always and parquet when an engine is installed.

    CSV is the portable contract for this repository.  Parquet is an optional
    acceleration artifact and never makes a dataset build fail just because a
    deployment omitted ``pyarrow``.
    """

    target = Path(output_dir)
    target.mkdir(parents=True, exist_ok=True)
    csv_path = target / f"{filename}.csv"
    frame.to_csv(csv_path, index=False)
    data_path = csv_path
    parquet_path: Path | None = None
    try:
        parquet_candidate = target / f"{filename}.parquet"
        frame.to_parquet(parquet_candidate, index=False)
        parquet_path = parquet_candidate
        data_path = parquet_candidate
    except (ImportError, ModuleNotFoundError, ValueError, OSError):
        parquet_path = None
    digest = hashlib.sha256(data_path.read_bytes()).hexdigest()
    completed = dict(manifest)
    completed["artifacts"] = {"primary": data_path.name, "csv": csv_path.name, "parquet": parquet_path.name if parquet_path else None}
    completed["sha256"] = digest
    manifest_path = target / "manifest.json"
    manifest_path.write_text(json.dumps(completed, indent=2, default=_json_safe), encoding="utf-8")
    return {"output_dir": str(target), "data_path": str(data_path), "csv_path": str(csv_path), "parquet_path": str(parquet_path) if parquet_path else None, "manifest_path": str(manifest_path), "manifest": completed}


def load_dataset(path: str | Path) -> pd.DataFrame:
    target = Path(path)
    if target.is_dir():
        parquet = target / "segments.parquet"
        csv = target / "segments.csv"
        if parquet.exists():
            try:
                return pd.read_parquet(parquet)
            except (ImportError, ModuleNotFoundError):
                pass
        target = csv
    if target.suffix.lower() == ".parquet":
        return pd.read_parquet(target)
    return pd.read_csv(target)
