"""Auditable quality gates for measured D1 segments.

Rows are flagged rather than removed.  The manifest can therefore explain why
segments were excluded, while callers choose ``is_training_eligible`` when
fitting a model.
"""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass
from typing import Any, Mapping

import pandas as pd


@dataclass(frozen=True)
class GateConfig:
    min_carrier_snr_db: float = 3.0
    max_noise_std_db: float = 3.0
    min_elevation_deg: float = 5.0
    min_samples: int = 5
    max_tle_age_days: float = 7.0
    min_station_observations: int = 10
    min_carrier_detect_fraction: float = 0.5
    edge_peak_bins: int = 2


QUALITY_GOOD = "GOOD"


def _number(row: Mapping[str, Any], key: str, default: float = 0.0) -> float:
    try:
        value = float(row.get(key, default))
        return value if value == value else default
    except (TypeError, ValueError):
        return default


def _truthy(value: Any) -> bool:
    if isinstance(value, str):
        return value.strip().lower() in {"1", "true", "yes", "bad", "failed", "suspect"}
    return bool(value)


def evaluate_segment(row: Mapping[str, Any], config: GateConfig | None = None) -> list[str]:
    """Return all applicable gate names for one segment."""

    config = config or GateConfig()
    flags: list[str] = []
    measured = _number(row, "measured_snr_db", _number(row, "snr_db", 0.0))
    if measured < config.min_carrier_snr_db:
        flags.append("NO_CARRIER")
    if _truthy(row.get("edge_peak")) or _number(row, "peak_offset", 999999) <= config.edge_peak_bins:
        # A missing peak_offset is represented by a large sentinel above.
        if row.get("edge_peak") is not None or "peak_offset" in row:
            flags.append("EDGE_PEAK")
    if _number(row, "noise_std_db", 0.0) > config.max_noise_std_db:
        flags.append("UNSTABLE_NOISE")
    if _number(row, "elevation_deg_median", _number(row, "elevation_deg", 0.0)) < config.min_elevation_deg:
        flags.append("LOW_ELEVATION")
    if int(_number(row, "n_samples", 0.0)) < config.min_samples:
        flags.append("SPARSE_SEGMENT")
    if _number(row, "tle_age_hours", 0.0) > config.max_tle_age_days * 24.0:
        flags.append("STALE_TLE")

    quality = str(row.get("quality_flag", "")).upper()
    status = str(row.get("status", "")).upper()
    if any(token in f"{quality}|{status}" for token in ("BAD", "FAILED", "FAILURE", "INVALID")):
        flags.append("BAD_OBSERVATION")
    if _truthy(row.get("parse_suspect")) or "PARSE_SUSPECT" in quality:
        flags.append("PARSE_SUSPECT")
    if _number(row, "station_obs_count", 0.0) < config.min_station_observations:
        flags.append("NEW_STATION")
    if _number(row, "carrier_detect_fraction", 1.0) < config.min_carrier_detect_fraction:
        flags.append("INTERMITTENT")
    return sorted(set(flags))


def apply_quality_gates(frame: pd.DataFrame, config: GateConfig | None = None) -> pd.DataFrame:
    """Annotate a frame with flags and a boolean training eligibility field."""

    config = config or GateConfig()
    result = frame.copy()
    if result.empty:
        result["gate_flags"] = pd.Series(dtype=str)
        result["is_training_eligible"] = pd.Series(dtype=bool)
        return result
    flags = [evaluate_segment(row, config) for row in result.to_dict("records")]
    result["gate_flags"] = ["|".join(items) for items in flags]
    # Preserve a raw good/bad status in quality_flag, but make the plan's
    # canonical GOOD value unambiguous for offset fitting and manifests.
    result["quality_flag"] = [QUALITY_GOOD if not items else "|".join(items) for items in flags]
    result["is_training_eligible"] = [not bool(items) for items in flags]
    return result


def gate_breakdown(frame: pd.DataFrame) -> dict[str, int]:
    counts: Counter[str] = Counter()
    if frame.empty:
        return {}
    for value in frame.get("gate_flags", pd.Series("", index=frame.index)).fillna(""):
        for flag in str(value).split("|"):
            if flag:
                counts[flag] += 1
    return dict(sorted(counts.items()))

