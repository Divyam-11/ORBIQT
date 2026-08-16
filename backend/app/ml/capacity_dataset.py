"""D2 capacity derivation from D1 residuals and the physics bridge."""

from __future__ import annotations

import math
from typing import Any, Iterable, Mapping

import pandas as pd

from ..config import Settings
from ..services.linkbudget import select_modcod


def beta_smoothed_outage(attempted: int, outages: int, alpha: float = 1.0, beta: float = 20.0) -> float:
    """Posterior mean outage probability with the plan's Beta(1, 20) prior."""

    attempted = max(0, int(attempted))
    outages = max(0, min(attempted, int(outages)))
    return (float(alpha) + outages) / (float(alpha + beta) + attempted)


def outage_rates(frame: pd.DataFrame) -> pd.DataFrame:
    if frame.empty:
        return pd.DataFrame(columns=["station_id", "elevation_bin", "attempted", "outages", "p_outage"])
    work = frame.copy()
    if "station_id" not in work:
        work["station_id"] = "unknown"
    if "elevation_bin" not in work:
        work["elevation_bin"] = 0
    work["is_outage"] = work.get("gate_flags", pd.Series("", index=work.index)).astype(str).str.contains("NO_CARRIER|BAD_OBSERVATION", regex=True)
    grouped = work.groupby(["station_id", "elevation_bin"], dropna=False)
    rows: list[dict[str, Any]] = []
    for (station_id, elevation_bin), group in grouped:
        attempted = len(group)
        outages = int(group["is_outage"].sum())
        rows.append({"station_id": str(station_id), "elevation_bin": int(elevation_bin), "attempted": attempted, "outages": outages, "p_outage": beta_smoothed_outage(attempted, outages)})
    return pd.DataFrame(rows)


def conformal_p10_correction(calibration_frame: pd.DataFrame, target_coverage: float = 0.1) -> float:
    """Additive dB correction that makes the raw lower quantile empirical."""

    if calibration_frame.empty:
        return 0.0
    required = {"measured_snr_db", "predicted_snr_db"}
    if not required.issubset(calibration_frame.columns):
        return 0.0
    residual = pd.to_numeric(calibration_frame["measured_snr_db"], errors="coerce") - pd.to_numeric(calibration_frame["predicted_snr_db"], errors="coerce")
    residual = residual.dropna()
    if residual.empty:
        return 0.0
    # A model's raw p10 residual is zero in the physics-only case.  The lower
    # empirical residual quantile is the additive conformal adjustment.
    return float(residual.quantile(max(0.0, min(1.0, target_coverage))))


def _quantile(values: pd.Series, q: float, fallback: float = 0.0) -> float:
    values = pd.to_numeric(values, errors="coerce").dropna()
    return float(values.quantile(q)) if not values.empty else fallback


def _capacity_from_snr(snr_db: float, duration_seconds: float, settings: Settings) -> int:
    _, efficiency = select_modcod(float(snr_db))
    bits = max(0.0, float(duration_seconds)) * settings.symbol_rate * efficiency
    usable = (1.0 - settings.protocol_overhead_frac) * (1.0 - settings.retransmission_allowance_frac)
    return max(0, int(round(bits * usable / 8.0)))


def derive_capacity_dataset(frame: pd.DataFrame, settings: Settings | None = None, conformal_correction_db: float = 0.0, duration_seconds: float | None = None) -> pd.DataFrame:
    """Derive p10/p50/p90 SNR and capacity rows from a measured D1 frame."""

    settings = settings or Settings()
    if frame.empty:
        return pd.DataFrame()
    work = frame.copy()
    # CSV round-trips can infer numeric-looking station IDs as integers while
    # outage_rates() deliberately emits canonical string IDs.  Normalize the
    # join keys before deriving rows so measured SatNOGS station IDs work the
    # same way as physics station names.
    if "station_id" in work:
        work["station_id"] = work["station_id"].map(lambda value: "unknown" if pd.isna(value) else str(value))
    if "elevation_bin" in work:
        work["elevation_bin"] = pd.to_numeric(work["elevation_bin"], errors="coerce").fillna(0).astype(int)
    work["residual_db"] = pd.to_numeric(work.get("residual_db", pd.Series(dtype=float)), errors="coerce")
    group_columns = [column for column in ("station_id", "satellite_norad", "transmitter_type", "elevation_bin") if column in work]
    if group_columns:
        residual_groups = {}
        for key, group in work.groupby(group_columns, dropna=False):
            # pandas returns a scalar key for a one-column groupby and a tuple
            # for multi-column groupby; normalise both to one lookup shape.
            normalized_key = (key,) if len(group_columns) == 1 else tuple(key)
            residual_groups[normalized_key] = group
    else:
        residual_groups = {(): work}
    output: list[dict[str, Any]] = []
    for index, row in work.iterrows():
        key = tuple(row[column] for column in group_columns)
        group = residual_groups.get(key, work)
        baseline = float(row.get("predicted_snr_db", 0.0) or 0.0)
        p10_snr = baseline + _quantile(group["residual_db"], 0.1, 0.0) + float(conformal_correction_db)
        p50_snr = baseline + _quantile(group["residual_db"], 0.5, 0.0)
        p90_snr = baseline + _quantile(group["residual_db"], 0.9, 0.0)
        p10_snr, p50_snr, p90_snr = sorted((p10_snr, p50_snr, p90_snr))
        duration = float(duration_seconds if duration_seconds is not None else max(1.0, settings.contact_sample_seconds))
        output.append({
            "row_id": row.get("row_id", index),
            "station_id": row.get("station_id"),
            "satellite_norad": row.get("satellite_norad"),
            "elevation_bin": row.get("elevation_bin"),
            "p10_snr_db": p10_snr,
            "p50_snr_db": p50_snr,
            "p90_snr_db": p90_snr,
            "p10_bytes": _capacity_from_snr(p10_snr, duration, settings),
            "p50_bytes": _capacity_from_snr(p50_snr, duration, settings),
            "p90_bytes": _capacity_from_snr(p90_snr, duration, settings),
            "p_outage": 0.0,
            "source": "d1_residual_bridge",
        })
    result = pd.DataFrame(output)
    rates = outage_rates(frame)
    if not rates.empty:
        result = result.merge(rates[["station_id", "elevation_bin", "p_outage"]], on=["station_id", "elevation_bin"], how="left", suffixes=("", "_rate"))
        result["p_outage"] = result["p_outage_rate"].fillna(result["p_outage"]).clip(0.0, 1.0)
        result = result.drop(columns=["p_outage_rate"])
    return result
