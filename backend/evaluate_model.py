"""Evaluate the saved pairwise ranker using the canonical chronological split."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any

import xgboost as xgb

try:
    from train_xgboost import (
        DEFAULT_MODEL_PATH,
        DEFAULT_REPORT_PATH,
        _ordered,
        build_report_text,
        chronological_split,
        default_data_path,
        evaluate_predictions,
        load_training_frame,
    )
except ModuleNotFoundError:  # pragma: no cover - supports ``python -m backend.evaluate_model``
    from backend.train_xgboost import (
        DEFAULT_MODEL_PATH,
        DEFAULT_REPORT_PATH,
        _ordered,
        build_report_text,
        chronological_split,
        default_data_path,
        evaluate_predictions,
        load_training_frame,
    )


def _load_training_metadata(model_path: Path) -> dict[str, Any]:
    metadata_path = model_path.with_name(f"{model_path.stem}.metadata.json")
    if not metadata_path.exists():
        return {}
    try:
        payload = json.loads(metadata_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}
    return payload if isinstance(payload, dict) else {}


def evaluate_model(
    data_path: str | Path | None = None,
    model_path: str | Path = DEFAULT_MODEL_PATH,
    report_path: str | Path = DEFAULT_REPORT_PATH,
) -> dict[str, Any]:
    """Load the saved model and write the same metrics used during training."""

    resolved_data_path = Path(data_path) if data_path is not None else default_data_path()
    resolved_model_path = Path(model_path)
    if not resolved_model_path.exists():
        raise FileNotFoundError(f"Model not found: {resolved_model_path}. Run train_xgboost.py first.")
    frame = load_training_frame(resolved_data_path)
    _, test, split_info = chronological_split(frame)
    ordered_test = _ordered(test)
    model = xgb.XGBRanker()
    model.load_model(resolved_model_path)
    predictions = model.predict(ordered_test[_feature_names(model, frame)])
    metadata = _load_training_metadata(resolved_model_path)
    summary: dict[str, Any] = {
        "data_path": str(resolved_data_path),
        "model_path": str(resolved_model_path),
        "split": split_info,
        "features": _feature_names(model, frame),
        "chronological_metrics": evaluate_predictions(ordered_test, predictions),
        "satellite_holdout": metadata.get(
            "satellite_holdout",
            {"status": "unavailable", "reason": "training metadata not found", "results": {}},
        ),
        "station_holdout": metadata.get(
            "station_holdout",
            {"status": "unavailable", "reason": "training metadata not found", "results": {}},
        ),
    }
    report = build_report_text(summary)
    output_path = Path(report_path)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(report + "\n", encoding="utf-8")
    summary["report_path"] = str(output_path)
    print(report)
    print(f"Metrics successfully exported to {output_path}")
    return summary


def _feature_names(model: xgb.XGBRanker, frame) -> list[str]:
    """Read the saved feature names when available, otherwise use the canonical list."""

    try:
        names = list(model.get_booster().feature_names or [])
    except (AttributeError, xgb.core.XGBoostError):
        names = []
    if names and all(name in frame.columns for name in names):
        return names
    try:
        from train_xgboost import FEATURES
    except ModuleNotFoundError:  # pragma: no cover
        from backend.train_xgboost import FEATURES
    return FEATURES


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data", help="Versioned dataset CSV; defaults to the newest generated dataset")
    parser.add_argument("--model", default=str(DEFAULT_MODEL_PATH))
    parser.add_argument("--report-output", default=str(DEFAULT_REPORT_PATH))
    args = parser.parse_args()
    print(json.dumps(evaluate_model(args.data, args.model, args.report_output), indent=2, allow_nan=False))


if __name__ == "__main__":
    main()
