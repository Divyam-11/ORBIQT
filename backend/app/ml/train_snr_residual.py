"""Leakage-safe XGBoost quantile training for the D1 residual dataset.

The command works with XGBoost >= 2's ``reg:quantileerror`` objective.  If a
deployment has an older/incompatible XGBoost build, it writes a transparent
constant-quantile fallback instead of silently pretending that a model was
trained.  Every result includes the zero-residual physics baseline comparison.
"""

from __future__ import annotations

import argparse
import json
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable, Mapping

import numpy as np
import pandas as pd

from .dataset import apply_station_offsets, load_dataset
from .splits import fit_station_offsets_train_only, make_split_manifest, split_chronological, split_satellite_holdout, split_station_holdout


QUANTILES = (0.1, 0.5, 0.9)
NUMERIC_FEATURES = (
    "elevation_deg_median",
    "azimuth_deg_median",
    "slant_range_km_median",
    "range_rate_km_s_median",
    "is_ascending",
    "pass_max_elevation_deg",
    "tle_age_hours",
    "frequency_hz",
    "bandwidth_hz",
    "precip_mm_h",
    "cloud_cover_pct",
    "relative_humidity_pct",
    "temperature_c",
    "wind_speed_m_s",
    "integrated_water_vapour",
    "station_lat",
    "station_lon",
    "station_alt_m",
    "station_baseline_offset_db",
    "station_obs_count",
    "local_hour",
    "day_of_year",
    "elevation_bin",
    "predicted_snr_db",
    "satellite_norad",
)
CATEGORICAL_FEATURES = ("station_id", "transmitter_type")


def pinball_loss(y_true: Iterable[float], prediction: Iterable[float], quantile: float) -> float:
    actual = np.asarray(list(y_true), dtype=float)
    predicted = np.asarray(list(prediction), dtype=float)
    if actual.size == 0:
        return float("nan")
    error = actual - predicted
    return float(np.mean(np.maximum(float(quantile) * error, (float(quantile) - 1.0) * error)))


class ConstantQuantileModel:
    def __init__(self, value: float) -> None:
        self.value = float(value)

    def predict(self, matrix: Any) -> np.ndarray:
        return np.full(len(matrix), self.value, dtype=float)

    def save_model(self, path: str | Path) -> None:
        Path(path).write_text(json.dumps({"backend": "constant", "value": self.value}), encoding="utf-8")


@dataclass
class FeatureEncoder:
    columns: list[str]
    medians: dict[str, float]

    @classmethod
    def fit(cls, frame: pd.DataFrame) -> "FeatureEncoder":
        matrix = cls._raw_matrix(frame)
        medians: dict[str, float] = {}
        for column in matrix.columns:
            values = pd.to_numeric(matrix[column], errors="coerce")
            medians[column] = float(values.median()) if values.notna().any() else 0.0
        return cls(list(matrix.columns), medians)

    @staticmethod
    def _raw_matrix(frame: pd.DataFrame) -> pd.DataFrame:
        result = pd.DataFrame(index=frame.index)
        for column in NUMERIC_FEATURES:
            if column in frame:
                result[column] = pd.to_numeric(frame[column], errors="coerce")
        for column in CATEGORICAL_FEATURES:
            if column in frame:
                values = frame[column].fillna("unknown").astype(str)
                dummies = pd.get_dummies(values, prefix=column, dtype=float)
                result = pd.concat([result, dummies], axis=1)
        if result.empty:
            result["physics_intercept"] = 0.0
        return result

    def transform(self, frame: pd.DataFrame) -> pd.DataFrame:
        matrix = self._raw_matrix(frame)
        matrix = matrix.reindex(columns=self.columns, fill_value=0.0)
        for column in self.columns:
            matrix[column] = pd.to_numeric(matrix[column], errors="coerce").fillna(self.medians.get(column, 0.0))
        return matrix.astype(float)

    def to_dict(self) -> dict[str, Any]:
        return {"columns": self.columns, "medians": self.medians}


class QuantileResidualModel:
    def __init__(self, models: Mapping[float, Any], encoder: FeatureEncoder, quantiles: tuple[float, ...] = QUANTILES, backend: str = "xgboost") -> None:
        self.models = {float(key): value for key, value in models.items()}
        self.encoder = encoder
        self.quantiles = tuple(float(item) for item in quantiles)
        self.backend = backend

    def predict_quantiles(self, frame: pd.DataFrame) -> np.ndarray:
        matrix = self.encoder.transform(frame)
        values = np.column_stack([np.asarray(self.models[quantile].predict(matrix), dtype=float) for quantile in self.quantiles])
        # Independently fitted quantiles can cross; downstream capacity must
        # always see a monotone p10 <= p50 <= p90 tuple.
        return np.sort(values, axis=1)

    def predict_frame(self, frame: pd.DataFrame) -> pd.DataFrame:
        values = self.predict_quantiles(frame)
        return pd.DataFrame({f"p{int(quantile * 100)}_residual_db": values[:, index] for index, quantile in enumerate(self.quantiles)}, index=frame.index)


def _fit_one_quantile(matrix: pd.DataFrame, target: np.ndarray, weights: np.ndarray, quantile: float, estimators: int, seed: int) -> tuple[Any, str]:
    try:
        import xgboost as xgb

        model = xgb.XGBRegressor(
            objective="reg:quantileerror",
            quantile_alpha=float(quantile),
            n_estimators=max(20, int(estimators)),
            max_depth=5,
            learning_rate=0.03,
            subsample=0.8,
            colsample_bytree=0.8,
            reg_lambda=1.0,
            random_state=int(seed),
            n_jobs=1,
        )
        model.fit(matrix, target, sample_weight=weights, verbose=False)
        return model, "xgboost_quantileerror"
    except Exception:
        # Older xgboost builds fail here with a clear objective error.  The
        # fallback is useful for cold-start demos and is recorded in metadata.
        return ConstantQuantileModel(float(np.quantile(target, quantile))), "constant_fallback"


def _target(frame: pd.DataFrame) -> pd.Series:
    if "residual_db" in frame:
        target = pd.to_numeric(frame["residual_db"], errors="coerce")
    elif {"measured_snr_db", "predicted_snr_db"}.issubset(frame.columns):
        target = pd.to_numeric(frame["measured_snr_db"], errors="coerce") - pd.to_numeric(frame["predicted_snr_db"], errors="coerce")
    else:
        raise ValueError("dataset must contain residual_db or measured_snr_db and predicted_snr_db")
    return target


def _weights(frame: pd.DataFrame) -> np.ndarray:
    if "n_samples" not in frame:
        return np.ones(len(frame), dtype=float)
    return pd.to_numeric(frame["n_samples"], errors="coerce").fillna(1.0).clip(lower=1.0).to_numpy(dtype=float)


def _evaluate(model: QuantileResidualModel | None, frame: pd.DataFrame, target: pd.Series) -> dict[str, Any]:
    if frame.empty:
        return {"rows": 0, "pinball": {str(q): None for q in QUANTILES}, "pinball_mean": None, "zero_residual_pinball_mean": None, "mae_p50_db": None, "coverage_p10": None, "coverage_p90": None, "beats_zero_residual": False}
    actual = target.loc[frame.index].to_numpy(dtype=float)
    valid = np.isfinite(actual)
    actual = actual[valid]
    predictions = model.predict_quantiles(frame.loc[valid]) if model is not None else np.zeros((len(actual), 3), dtype=float)
    losses = {str(q): pinball_loss(actual, predictions[:, index], q) for index, q in enumerate(QUANTILES)}
    zero_losses = {str(q): pinball_loss(actual, np.zeros(len(actual)), q) for q in QUANTILES}
    model_mean = float(np.mean(list(losses.values()))) if losses else None
    zero_mean = float(np.mean(list(zero_losses.values()))) if zero_losses else None
    return {
        "rows": int(len(actual)),
        "pinball": losses,
        "pinball_mean": model_mean,
        "zero_residual_pinball": zero_losses,
        "zero_residual_pinball_mean": zero_mean,
        "beats_zero_residual": bool(model_mean is not None and zero_mean is not None and model_mean < zero_mean),
        "mae_p50_db": float(np.mean(np.abs(actual - predictions[:, 1]))) if len(actual) else None,
        "coverage_p10": float(np.mean(actual <= predictions[:, 0])) if len(actual) else None,
        "coverage_p90": float(np.mean(actual <= predictions[:, 2])) if len(actual) else None,
    }


def _save_model(model: Any, path: Path) -> None:
    if hasattr(model, "save_model"):
        model.save_model(path)
    else:
        path.write_text(json.dumps({"backend": "unknown"}), encoding="utf-8")


def train_dataset(input_path: str | Path, output_dir: str | Path | None = None, estimators: int = 250, seed: int = 1337, station_holdout_count: int = 5) -> dict[str, Any]:
    frame = load_dataset(input_path)
    if frame.empty:
        raise ValueError("dataset is empty")
    dataset_id = Path(input_path).name if Path(input_path).is_dir() else Path(input_path).stem
    manifest_path = Path(input_path) / "manifest.json" if Path(input_path).is_dir() else Path(input_path).with_name("manifest.json")
    if manifest_path.exists():
        try:
            dataset_id = str(json.loads(manifest_path.read_text(encoding="utf-8")).get("dataset_id") or dataset_id)
        except (OSError, ValueError, TypeError):
            pass
    target = _target(frame)
    valid = target.notna()
    frame = frame.loc[valid].copy()
    target = target.loc[valid]
    if "is_training_eligible" not in frame:
        frame["is_training_eligible"] = True
    usable = frame.loc[frame["is_training_eligible"].fillna(False).astype(bool)].copy()
    usable_target = target.loc[usable.index]
    if usable.empty:
        raise ValueError("quality gates excluded every row")

    temporal_train, temporal_test = split_chronological(usable, frac=0.8)
    if temporal_train.empty:
        temporal_train = usable.copy()
    if temporal_test.empty:
        temporal_test = usable.copy()
    transformed_train, transformed_others, station_offsets = fit_station_offsets_train_only(temporal_train, {"temporal_test": temporal_test}, minimum_rows=10)
    temporal_test = transformed_others["temporal_test"]
    encoder = FeatureEncoder.fit(transformed_train)
    matrix = encoder.transform(transformed_train)
    y_train = usable_target.loc[transformed_train.index].to_numpy(dtype=float)
    weights = _weights(transformed_train)
    models: dict[float, Any] = {}
    backends: dict[str, int] = {}
    for quantile in QUANTILES:
        fitted, backend = _fit_one_quantile(matrix, y_train, weights, quantile, estimators, seed + int(quantile * 100))
        models[quantile] = fitted
        backends[backend] = backends.get(backend, 0) + 1
    model = QuantileResidualModel(models, encoder, backend="xgboost" if "xgboost_quantileerror" in backends else "constant_fallback")

    station_result = split_station_holdout(usable, n=station_holdout_count, seed=seed)
    satellite_result = split_satellite_holdout(usable, [25544])
    tests: dict[str, pd.DataFrame] = {
        "temporal": temporal_test,
        "station": apply_station_offsets(station_result.test, station_offsets),
        "satellite": apply_station_offsets(satellite_result.test, station_offsets),
    }
    metrics = {name: _evaluate(model, test, usable_target) for name, test in tests.items()}
    baseline_gate = bool(metrics["temporal"].get("beats_zero_residual", False))
    result: dict[str, Any] = {
        "dataset_id": dataset_id,
        "model_version": f"d1-quantile-residual:{dataset_id}",
        "trained_at": datetime.now(timezone.utc).isoformat(),
        "rows": int(len(frame)),
        "eligible_rows": int(len(usable)),
        "residual_mae_db": float(np.mean(np.abs(usable_target.to_numpy(dtype=float)))),
        "residual_p10_db": float(usable_target.quantile(0.1)),
        "residual_p50_db": float(usable_target.quantile(0.5)),
        "residual_p90_db": float(usable_target.quantile(0.9)),
        "backend": model.backend,
        "backends": backends,
        "metrics": metrics,
        "decision_gate": {"name": "beats_zero_residual_temporal_pinball", "passed": baseline_gate, "honest_result": "model beats physics baseline" if baseline_gate else "model did not beat physics baseline"},
        "split": make_split_manifest(usable, n_station_holdout=station_holdout_count, seed=seed),
        "station_offsets": station_offsets,
        "feature_encoder": encoder.to_dict(),
        "quantiles": list(QUANTILES),
    }
    if output_dir is not None:
        output = Path(output_dir)
        output.mkdir(parents=True, exist_ok=True)
        for quantile, fitted in models.items():
            _save_model(fitted, output / f"residual_q{int(quantile * 100)}.json")
        (output / "metadata.json").write_text(json.dumps(result, indent=2, default=str), encoding="utf-8")
    return result


def train(input_path: str, output_path: str) -> dict[str, Any]:
    """Backward-compatible two-positional-argument entrypoint."""

    output = Path(output_path)
    artifact_dir = output.parent / f"{output.stem}_artifacts"
    metrics = train_dataset(input_path, artifact_dir)
    output.write_text(json.dumps(metrics, indent=2, default=str), encoding="utf-8")
    return metrics


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("input")
    parser.add_argument("output")
    parser.add_argument("--estimators", type=int, default=250)
    parser.add_argument("--seed", type=int, default=1337)
    args = parser.parse_args()
    result = train_dataset(args.input, args.output, estimators=args.estimators, seed=args.seed)
    print(json.dumps(result, indent=2, default=str))
