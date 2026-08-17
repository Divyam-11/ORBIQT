"""Train and evaluate the historical pass pairwise ranker.

The split is chronological at pass granularity. Additional leave-one-target-
out fits measure whether the ranker generalises to a satellite or station it
did not see during fitting. Ranking by elevation is reported as a deliberately
simple baseline.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any, Iterable, Mapping

import numpy as np
import pandas as pd
import xgboost as xgb
from scipy.stats import kendalltau
from sklearn.metrics import ndcg_score


MODULE_DIR = Path(__file__).resolve().parent
DEFAULT_MODEL_PATH = MODULE_DIR / "sat_xai_ranker.json"
DEFAULT_REPORT_PATH = MODULE_DIR / "evaluation_report.txt"

# Keep the serving contract intentionally small and physics-facing. Do not
# include snr_db_physics: that column is the deterministic formula that created
# the label and would recreate the circular evaluation problem.
try:
    from app.services.ranker import FEATURES as RANKER_FEATURES
except ModuleNotFoundError:  # pragma: no cover - repository-root imports
    from backend.app.services.ranker import FEATURES as RANKER_FEATURES

FEATURES = list(RANKER_FEATURES)


def default_data_path(base_dir: Path = MODULE_DIR) -> Path:
    """Prefer the newest versioned dataset, retaining a legacy fallback."""

    dataset_root = base_dir / "data" / "datasets"
    candidates = list(dataset_root.glob("*/historical_training_data.csv")) if dataset_root.exists() else []
    if candidates:
        return max(candidates, key=lambda path: path.stat().st_mtime)
    return base_dir / "historical_training_data.csv"


def _numeric_columns() -> list[str]:
    return [column for column in FEATURES if column != "station_code"]


def load_training_frame(data_path: str | Path) -> pd.DataFrame:
    """Load a dataset and derive pass-local relevance labels."""

    path = Path(data_path)
    if not path.exists():
        raise FileNotFoundError(f"Dataset not found: {path}. Run data_pipeline.py first.")
    frame = pd.read_csv(path)
    required = {"pass_id", "timestamp", "snr_db", "elevation_deg"}
    missing = sorted(required.difference(frame.columns))
    if missing:
        raise ValueError(f"Dataset is missing required columns: {', '.join(missing)}")

    frame = frame.copy()
    frame["pass_id"] = frame["pass_id"].astype(str)
    frame["timestamp_dt"] = pd.to_datetime(frame["timestamp"], utc=True, errors="coerce")
    frame = frame.dropna(subset=["pass_id", "timestamp_dt", "snr_db", "elevation_deg"]).copy()
    if frame.empty:
        raise ValueError("Dataset has no usable rows after timestamp/label validation")
    frame["pass_start"] = frame.groupby("pass_id")["timestamp_dt"].transform("min")

    # The new generator supplies these columns. Fill legacy datasets so the
    # training/evaluation command remains useful while the new path rolls out.
    for column in _numeric_columns():
        if column not in frame.columns:
            frame[column] = 0.0
        frame[column] = pd.to_numeric(frame[column], errors="coerce").fillna(0.0)
    if "station_id" not in frame.columns:
        frame["station_id"] = "unknown"
    station_values = frame["station_id"].astype(str)
    station_categories = sorted(station_values.unique())
    frame["station_code"] = pd.Categorical(station_values, categories=station_categories).codes.astype(float)

    frame["relevance"] = (
        frame.groupby("pass_id", sort=False)["snr_db"].rank(method="dense").astype(int) - 1
    )
    return frame.sort_values(["pass_start", "pass_id", "timestamp_dt"]).reset_index(drop=True)


def chronological_split(
    frame: pd.DataFrame,
    train_fraction: float = 0.8,
) -> tuple[pd.DataFrame, pd.DataFrame, dict[str, Any]]:
    """Split complete passes chronologically, never splitting a pass."""

    if not 0.0 < train_fraction < 1.0:
        raise ValueError("train_fraction must be between zero and one")
    passes = (
        frame[["pass_id", "pass_start"]]
        .drop_duplicates("pass_id")
        .sort_values(["pass_start", "pass_id"])
        .reset_index(drop=True)
    )
    if len(passes) < 2:
        raise ValueError("At least two passes are required for a chronological split")
    split_index = max(1, int(np.floor(len(passes) * train_fraction)))
    split_index = min(split_index, len(passes) - 1)
    train_ids = set(passes.iloc[:split_index]["pass_id"])
    test_ids = set(passes.iloc[split_index:]["pass_id"])
    train = frame[frame["pass_id"].isin(train_ids)].sort_values(["pass_start", "pass_id", "timestamp_dt"]).copy()
    test = frame[frame["pass_id"].isin(test_ids)].sort_values(["pass_start", "pass_id", "timestamp_dt"]).copy()
    info = {
        "method": "chronological_by_pass_start",
        "train_fraction": train_fraction,
        "train_passes": int(len(train_ids)),
        "test_passes": int(len(test_ids)),
        "train_end": train["pass_start"].max().isoformat() if not train.empty else None,
        "test_start": test["pass_start"].min().isoformat() if not test.empty else None,
    }
    return train, test, info


def _group_sizes(frame: pd.DataFrame) -> np.ndarray:
    ordered = frame.sort_values(["pass_start", "pass_id", "timestamp_dt"])
    return ordered.groupby("pass_id", sort=False).size().to_numpy(dtype=np.uint32)


def _ordered(frame: pd.DataFrame) -> pd.DataFrame:
    return frame.sort_values(["pass_start", "pass_id", "timestamp_dt"]).reset_index(drop=True)


def fit_ranker(
    train_frame: pd.DataFrame,
    validation_frame: pd.DataFrame | None = None,
    *,
    estimators: int = 150,
    seed: int = 42,
) -> xgb.XGBRanker:
    """Fit one pairwise ranker on complete, ordered pass groups."""

    train = _ordered(train_frame)
    if train["pass_id"].nunique() < 1:
        raise ValueError("Ranker training requires at least one pass")
    model = xgb.XGBRanker(
        tree_method="hist",
        objective="rank:pairwise",
        learning_rate=0.05,
        max_depth=5,
        n_estimators=max(1, int(estimators)),
        random_state=int(seed),
        subsample=0.9,
        colsample_bytree=0.9,
        eval_metric="ndcg",
    )
    fit_kwargs: dict[str, Any] = {
        "group": _group_sizes(train),
        "verbose": False,
    }
    if validation_frame is not None and not validation_frame.empty:
        validation = _ordered(validation_frame)
        fit_kwargs["eval_set"] = [(validation[FEATURES], validation["relevance"])]
        fit_kwargs["eval_group"] = [_group_sizes(validation)]
    model.fit(train[FEATURES], train["relevance"], **fit_kwargs)
    return model


def _metric_for_rows(frame: pd.DataFrame, predictions: Iterable[float]) -> dict[str, Any]:
    evaluation = frame.copy().reset_index(drop=True)
    evaluation["prediction"] = np.asarray(list(predictions), dtype=float)
    model_ndcg: list[float] = []
    elevation_ndcg: list[float] = []
    kendall: list[float] = []
    for _, group in evaluation.groupby("pass_id", sort=False):
        if len(group) < 2:
            continue
        actual = group["relevance"].to_numpy(dtype=float)
        predicted = group["prediction"].to_numpy(dtype=float)
        elevation = group["elevation_deg"].to_numpy(dtype=float)
        try:
            model_ndcg.append(float(ndcg_score(np.asarray([actual]), np.asarray([predicted]))))
            elevation_ndcg.append(float(ndcg_score(np.asarray([actual]), np.asarray([elevation]))))
        except ValueError:
            continue
        if len(np.unique(actual)) > 1 and len(np.unique(predicted)) > 1:
            tau, _ = kendalltau(actual, predicted)
            if not np.isnan(tau):
                kendall.append(float(tau))
    return {
        "passes": int(len(model_ndcg)),
        "ndcg": float(np.mean(model_ndcg)) if model_ndcg else None,
        "kendall_tau": float(np.mean(kendall)) if kendall else None,
        "elevation_baseline_ndcg": float(np.mean(elevation_ndcg)) if elevation_ndcg else None,
        "ndcg_minus_elevation_baseline": (
            float(np.mean(model_ndcg) - np.mean(elevation_ndcg)) if model_ndcg and elevation_ndcg else None
        ),
    }


def evaluate_predictions(frame: pd.DataFrame, predictions: Iterable[float]) -> dict[str, Any]:
    """Return pooled and per-satellite metrics for a prediction vector."""

    frame = frame.reset_index(drop=True)
    prediction_array = np.asarray(list(predictions), dtype=float)
    if len(prediction_array) != len(frame):
        raise ValueError("Prediction count does not match evaluation rows")
    result: dict[str, Any] = {"overall": _metric_for_rows(frame, prediction_array), "per_satellite": {}}
    for satellite, group in frame.groupby("satellite_norad", dropna=False, sort=True):
        indices = group.index.to_numpy()
        result["per_satellite"][str(satellite)] = _metric_for_rows(group, prediction_array[indices])
    for station, group in frame.groupby("station_id", dropna=False, sort=True):
        indices = group.index.to_numpy()
        result.setdefault("per_station", {})[str(station)] = _metric_for_rows(group, prediction_array[indices])
    return result


def leave_one_target_out(
    frame: pd.DataFrame,
    target_column: str,
    *,
    estimators: int = 150,
    seed: int = 42,
) -> dict[str, Any]:
    """Fit/evaluate a model for each held-out satellite or station."""

    if target_column not in frame.columns:
        return {"status": "unavailable", "reason": f"missing column: {target_column}", "results": {}}
    values = sorted(frame[target_column].astype(str).dropna().unique())
    if len(values) < 2:
        return {
            "status": "unavailable",
            "reason": f"requires at least two {target_column} values",
            "results": {},
        }
    results: dict[str, Any] = {}
    for held_out in values:
        train = frame[frame[target_column].astype(str) != held_out].copy()
        test = frame[frame[target_column].astype(str) == held_out].copy()
        if train["pass_id"].nunique() < 2 or test["pass_id"].nunique() < 1:
            results[held_out] = {"status": "unavailable", "reason": "insufficient pass groups"}
            continue
        model = fit_ranker(train, estimators=estimators, seed=seed)
        ordered_test = _ordered(test)
        predictions = model.predict(ordered_test[FEATURES])
        results[held_out] = {"status": "ok", **_metric_for_rows(ordered_test, predictions)}
    return {"status": "ok", "results": results}


def _metric_text(metrics: Mapping[str, Any]) -> str:
    if metrics.get("status") == "unavailable":
        return f"unavailable ({metrics.get('reason', 'not computed')})"
    ndcg = metrics.get("ndcg")
    baseline = metrics.get("elevation_baseline_ndcg")
    tau = metrics.get("kendall_tau")
    if all(value is not None for value in (ndcg, baseline, tau)):
        return f"NDCG={ndcg:.4f} | elevation baseline={baseline:.4f} | Kendall tau={tau:.4f}"
    return "insufficient rank variation"


def build_report_text(summary: Mapping[str, Any]) -> str:
    split = summary["split"]
    metrics = summary["chronological_metrics"]
    lines = [
        "=======================================",
        "      ORBIQT MODEL EVALUATION REPORT",
        "=======================================",
        f"Dataset: {summary['data_path']}",
        "Dataset Split Details:",
        f"- Total Historical Passes  : {split['train_passes'] + split['test_passes']}",
        f"- Training Data Passes     : {split['train_passes']} (chronological first 80%)",
        f"- Blind Test Set Passes    : {split['test_passes']} (chronological final 20%)",
        "",
        "Chronological Pairwise Ranking Metrics:",
        f"- Overall NDCG Score       : {_metric_text(metrics['overall'])}",
        "",
        "Per-satellite chronological metrics:",
    ]
    for satellite, values in metrics.get("per_satellite", {}).items():
        lines.append(f"- {satellite}: {_metric_text(values)}")
    lines.extend(["", "Leave-one-satellite-out holdout:"])
    satellite_holdout = summary["satellite_holdout"]
    if satellite_holdout.get("status") == "unavailable":
        lines.append(f"- {_metric_text(satellite_holdout)}")
    else:
        for target, values in satellite_holdout.get("results", {}).items():
            lines.append(f"- held out {target}: {_metric_text(values)}")
    lines.extend(["", "Leave-one-station-out holdout:"])
    station_holdout = summary["station_holdout"]
    if station_holdout.get("status") == "unavailable":
        lines.append(f"- {_metric_text(station_holdout)}")
    else:
        for target, values in station_holdout.get("results", {}).items():
            lines.append(f"- held out {target}: {_metric_text(values)}")
    lines.extend(
        [
            "",
            "Interpretation:",
            "The elevation-only NDCG is a baseline, not a model result. A trained ranker that does not beat it is reported as such.",
            "The label includes seeded stochastic effects and is kept separate from snr_db_physics, so near-perfect scores are not expected by construction.",
            "=======================================",
        ]
    )
    return "\n".join(lines)


def train_ranker(
    data_path: str | Path | None = None,
    model_path: str | Path = DEFAULT_MODEL_PATH,
    report_path: str | Path | None = DEFAULT_REPORT_PATH,
    *,
    estimators: int = 150,
    seed: int = 42,
) -> dict[str, Any]:
    """Train the main model and compute all requested evaluation slices."""

    resolved_data_path = Path(data_path) if data_path is not None else default_data_path()
    frame = load_training_frame(resolved_data_path)
    train, test, split_info = chronological_split(frame)
    model = fit_ranker(train, test, estimators=estimators, seed=seed)
    ordered_test = _ordered(test)
    predictions = model.predict(ordered_test[FEATURES])
    chronological_metrics = evaluate_predictions(ordered_test, predictions)
    summary: dict[str, Any] = {
        "data_path": str(resolved_data_path),
        "model_path": str(model_path),
        "split": split_info,
        "features": FEATURES,
        "chronological_metrics": chronological_metrics,
        "satellite_holdout": leave_one_target_out(frame, "satellite_norad", estimators=estimators, seed=seed),
        "station_holdout": leave_one_target_out(frame, "station_id", estimators=estimators, seed=seed),
    }

    model_output = Path(model_path)
    model_output.parent.mkdir(parents=True, exist_ok=True)
    model.save_model(model_output)
    metadata_path = model_output.with_name(f"{model_output.stem}.metadata.json")
    metadata_path.write_text(json.dumps(summary, indent=2, allow_nan=False) + "\n", encoding="utf-8")
    summary["metadata_path"] = str(metadata_path)
    report = build_report_text(summary)
    if report_path is not None:
        report_output = Path(report_path)
        report_output.parent.mkdir(parents=True, exist_ok=True)
        report_output.write_text(report + "\n", encoding="utf-8")
        summary["report_path"] = str(report_output)
    print(report)
    print(f"Model successfully saved to {model_output}")
    return summary


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data", help="Versioned dataset CSV; defaults to the newest generated dataset")
    parser.add_argument("--model-output", default=str(DEFAULT_MODEL_PATH))
    parser.add_argument("--report-output", default=str(DEFAULT_REPORT_PATH))
    parser.add_argument("--estimators", type=int, default=150)
    parser.add_argument("--seed", type=int, default=42)
    args = parser.parse_args()
    summary = train_ranker(
        data_path=args.data,
        model_path=args.model_output,
        report_path=args.report_output,
        estimators=args.estimators,
        seed=args.seed,
    )
    print(json.dumps(summary, indent=2, allow_nan=False))


if __name__ == "__main__":
    main()
