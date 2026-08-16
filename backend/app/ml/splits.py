"""Leakage-safe dataset splits and train-only derived features."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

import numpy as np
import pandas as pd

from .dataset import apply_station_offsets, compute_station_offsets


@dataclass
class SplitResult:
    train: pd.DataFrame
    test: pd.DataFrame
    metadata: dict[str, Any]


def _time_column(frame: pd.DataFrame) -> pd.Series:
    for column in ("utc_timestamp", "segment_start_utc", "timestamp", "t"):
        if column in frame:
            return pd.to_datetime(frame[column], utc=True, errors="coerce").fillna(pd.Timestamp("1970-01-01", tz="UTC"))
    return pd.Series(pd.Timestamp("1970-01-01", tz="UTC"), index=frame.index)


def _group_column(frame: pd.DataFrame, group: str) -> pd.Series:
    fallback = pd.Series(frame.index.astype(str), index=frame.index)
    if group in frame:
        return frame[group].fillna(fallback).astype(str)
    for fallback in ("pass_id", "observation_id", "row_id"):
        if fallback in frame:
            return frame[fallback].fillna(pd.Series(frame.index.astype(str), index=frame.index)).astype(str)
    return pd.Series(frame.index.astype(str), index=frame.index)


def split_chronological(frame: pd.DataFrame, frac: float = 0.8, group: str = "pass_id") -> tuple[pd.DataFrame, pd.DataFrame]:
    """Split whole pass groups in time order; no group straddles the cut."""

    if frame.empty:
        return frame.copy(), frame.copy()
    frac = min(0.99, max(0.01, float(frac)))
    work = frame.copy()
    times = _time_column(work)
    groups = _group_column(work, group)
    group_frame = pd.DataFrame({"group": groups, "time": times, "rows": 1}, index=work.index).groupby("group").agg(time=("time", "max"), rows=("rows", "sum"))
    group_frame = group_frame.sort_values(["time", "group"])
    target = max(1, min(len(work) - 1, int(round(len(work) * frac)))) if len(work) > 1 else len(work)
    cumulative = group_frame["rows"].cumsum()
    # Choose the closest boundary while ensuring the first available group is
    # not silently dropped from either side.
    if len(group_frame) <= 1:
        train_groups = set(group_frame.index if frac >= 1 else [])
    else:
        split_index = int(np.argmin(np.abs(cumulative.to_numpy() - target)))
        train_groups = set(group_frame.index[: split_index + 1])
        if len(train_groups) == len(group_frame):
            train_groups.remove(group_frame.index[-1])
    train_mask = groups.isin(train_groups)
    train = work.loc[train_mask].copy()
    test = work.loc[~train_mask].copy()
    return train, test


def pick_stations(frame: pd.DataFrame, n: int = 5, seed: int = 1337, stratify_by: str = "obs_count_tercile") -> list[str]:
    """Select deterministic station holdouts across observation-depth strata."""

    if frame.empty or "station_id" not in frame:
        return []
    if "station_obs_count" in frame:
        counts = pd.to_numeric(frame["station_obs_count"], errors="coerce").fillna(0).groupby(frame["station_id"]).max().sort_values()
    else:
        counts = frame.groupby("station_id").size().sort_values()
    stations = [str(item) for item in counts.index]
    if not stations:
        return []
    n = max(0, min(int(n), len(stations)))
    if n == 0:
        return []
    if stratify_by != "obs_count_tercile" or len(stations) < 3:
        rng = np.random.default_rng(seed)
        return sorted(rng.choice(np.array(stations), size=n, replace=False).tolist())
    strata = pd.qcut(counts.rank(method="first"), q=3, labels=False, duplicates="drop")
    buckets: dict[int, list[str]] = {}
    for station, bucket in strata.items():
        buckets.setdefault(int(bucket), []).append(str(station))
    rng = np.random.default_rng(seed)
    chosen: list[str] = []
    ordered_buckets = sorted(buckets)
    for index in range(n):
        bucket = buckets[ordered_buckets[index % len(ordered_buckets)]]
        available = [item for item in bucket if item not in chosen]
        if not available:
            available = [item for item in stations if item not in chosen]
        if available:
            chosen.append(str(rng.choice(np.array(sorted(available)))))
    return sorted(chosen)


def split_station_holdout(frame: pd.DataFrame, holdout_stations: list[str] | None = None, n: int = 5, seed: int = 1337) -> SplitResult:
    holdout = holdout_stations or pick_stations(frame, n=n, seed=seed)
    mask = frame.get("station_id", pd.Series("", index=frame.index)).astype(str).isin({str(item) for item in holdout})
    return SplitResult(frame.loc[~mask].copy(), frame.loc[mask].copy(), {"holdout_stations": sorted({str(item) for item in holdout})})


def station_holdout(frame: pd.DataFrame, n: int = 5, seed: int = 1337) -> tuple[pd.DataFrame, pd.DataFrame, list[str]]:
    result = split_station_holdout(frame, n=n, seed=seed)
    return result.train, result.test, result.metadata["holdout_stations"]


def split_satellite_holdout(frame: pd.DataFrame, norads: list[int] | None = None) -> SplitResult:
    holdout = [int(item) for item in (norads or [25544])]
    values = pd.to_numeric(frame.get("satellite_norad", pd.Series(0, index=frame.index)), errors="coerce").fillna(0).astype(int)
    mask = values.isin(set(holdout))
    return SplitResult(frame.loc[~mask].copy(), frame.loc[mask].copy(), {"holdout_satellites": holdout})


def satellite_holdout(frame: pd.DataFrame, norads: list[int] | None = None) -> tuple[pd.DataFrame, pd.DataFrame]:
    result = split_satellite_holdout(frame, norads)
    return result.train, result.test


def fit_station_offsets_train_only(train: pd.DataFrame, other_frames: Mapping[str, pd.DataFrame] | None = None, minimum_rows: int = 10) -> tuple[pd.DataFrame, dict[str, pd.DataFrame], dict[str, float]]:
    """Fit offsets on ``train`` and apply the frozen values everywhere else."""

    offsets = compute_station_offsets(train, minimum_rows=minimum_rows)
    transformed_train = apply_station_offsets(train, offsets)
    transformed_others = {name: apply_station_offsets(frame, offsets) for name, frame in (other_frames or {}).items()}
    return transformed_train, transformed_others, offsets


def make_split_manifest(frame: pd.DataFrame, frac: float = 0.8, n_station_holdout: int = 5, seed: int = 1337, satellite_holdouts: list[int] | None = None) -> dict[str, Any]:
    temporal_train, temporal_test = split_chronological(frame, frac=frac)
    station_result = split_station_holdout(frame, n=n_station_holdout, seed=seed)
    satellite_result = split_satellite_holdout(frame, satellite_holdouts)
    times = _time_column(frame)
    cut = _time_column(temporal_test).min().isoformat() if not temporal_test.empty else None
    return {
        "method": "grouped_chronological",
        "temporal_cut": cut,
        "temporal": {"train_rows": int(len(temporal_train)), "test_rows": int(len(temporal_test))},
        "station_holdout": {"train_rows": int(len(station_result.train)), "test_rows": int(len(station_result.test)), "holdout_stations": station_result.metadata["holdout_stations"]},
        "satellite_holdout": {"train_rows": int(len(satellite_result.train)), "test_rows": int(len(satellite_result.test)), "holdout_satellites": satellite_result.metadata["holdout_satellites"]},
        "date_start": times.min().isoformat() if len(times) else None,
        "date_end": times.max().isoformat() if len(times) else None,
    }


def assert_no_group_straddle(train: pd.DataFrame, test: pd.DataFrame, group: str = "pass_id") -> None:
    train_groups = set(_group_column(train, group).astype(str))
    test_groups = set(_group_column(test, group).astype(str))
    overlap = train_groups.intersection(test_groups)
    if overlap:
        raise AssertionError(f"groups straddle split: {sorted(overlap)[:5]}")
