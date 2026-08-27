"""Loading and serving the canonical historical pairwise ranker."""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
import xgboost as xgb


FEATURES: tuple[str, ...] = (
    "slant_range_km",
    "elevation_deg",
    "rain_rate_mmh",
    "humidity",
    "cloud_cover",
    "f107_flux",
    "k_index",
)


class RankerConfigurationError(RuntimeError):
    """Raised when the model and its declared feature contract disagree."""


@dataclass
class PairwiseRanker:
    model: xgb.XGBRanker
    metadata: dict[str, Any]
    model_path: Path

    @classmethod
    def load(cls, model_path: str | Path) -> "PairwiseRanker":
        path = Path(model_path)
        metadata_path = path.with_name(f"{path.stem}.metadata.json")
        if not path.exists():
            raise FileNotFoundError(f"Pairwise ranker artifact not found: {path}")
        if not metadata_path.exists():
            raise FileNotFoundError(f"Pairwise ranker metadata not found: {metadata_path}")

        try:
            metadata = json.loads(metadata_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as error:
            raise RankerConfigurationError(f"Could not read pairwise ranker metadata: {metadata_path}") from error
        if not isinstance(metadata, dict):
            raise RankerConfigurationError("Pairwise ranker metadata must be a JSON object")

        declared_features = tuple(str(value) for value in metadata.get("features", ()))
        if declared_features != FEATURES:
            raise RankerConfigurationError(
                f"Pairwise ranker metadata features {declared_features!r} do not match {FEATURES!r}"
            )

        model = xgb.XGBRanker()
        try:
            model.load_model(str(path))
        except Exception as error:  # xgboost exposes several version-specific exceptions
            raise RankerConfigurationError(f"Could not load pairwise ranker artifact: {path}") from error
        model_features = tuple(str(value) for value in (model.get_booster().feature_names or ()))
        if model_features and model_features != FEATURES:
            raise RankerConfigurationError(
                f"Pairwise ranker artifact features {model_features!r} do not match {FEATURES!r}"
            )
        return cls(model=model, metadata=metadata, model_path=path)

    @property
    def version(self) -> str:
        return f"xgboost-pairwise:{self.model_path.name}"

    def _matrix(self, frame: pd.DataFrame) -> pd.DataFrame:
        missing = [feature for feature in FEATURES if feature not in frame.columns]
        if missing:
            raise ValueError(f"Pairwise ranker input is missing features: {', '.join(missing)}")
        matrix = frame.loc[:, list(FEATURES)].apply(pd.to_numeric, errors="coerce")
        if not np.isfinite(matrix.to_numpy(dtype=float)).all():
            raise ValueError("Pairwise ranker input contains non-finite feature values")
        return matrix

    def predict(self, frame: pd.DataFrame) -> np.ndarray:
        matrix = self._matrix(frame)
        return np.asarray(self.model.predict(matrix), dtype=float)

    def roster_matches(self, catalog: Any) -> bool:
        """Return whether the artifact metadata describes the live catalog.

        Older artifacts do not have a dedicated roster object, so the
        per-satellite and per-station evaluation keys are used as the
        backwards-compatible roster record.  A future training run can add
        ``metadata.roster`` without changing this guard.
        """

        roster = self.metadata.get("roster")
        if isinstance(roster, dict):
            actual_satellites = {str(value) for value in roster.get("satellites", ())}
            actual_stations = {str(value) for value in roster.get("stations", ())}
        else:
            metrics = self.metadata.get("chronological_metrics") or {}
            actual_satellites = {str(value) for value in (metrics.get("per_satellite") or {}).keys()}
            actual_stations = {str(value) for value in (metrics.get("per_station") or {}).keys()}
        expected_satellites = {str(satellite.norad_id) for satellite in catalog.satellites()}
        expected_stations = {str(station.id) for station in catalog.stations()}
        return actual_satellites == expected_satellites and actual_stations == expected_stations

    def contributions(self, frame: pd.DataFrame) -> tuple[float, list[dict[str, Any]]]:
        """Return a tree contribution receipt for one or more rows."""

        matrix = self._matrix(frame)
        booster = self.model.get_booster()
        values = np.asarray(
            booster.predict(xgb.DMatrix(matrix, feature_names=list(FEATURES)), pred_contribs=True),
            dtype=float,
        )
        if values.ndim != 2 or values.shape[1] != len(FEATURES) + 1:
            raise ValueError("Pairwise ranker returned an invalid contribution matrix")
        row = values[0]
        return float(row[-1]), [
            {
                "name": feature,
                "actual_value": float(matrix.iloc[0][feature]),
                "contribution": float(row[index]),
            }
            for index, feature in enumerate(FEATURES)
        ]

    def info(self) -> dict[str, Any]:
        overall = ((self.metadata.get("chronological_metrics") or {}).get("overall") or {}).copy()
        split = (self.metadata.get("split") or {}).copy()
        return {
            "model_version": self.version,
            "status": "loaded",
            "artifact_path": str(self.model_path),
            "features": [
                {"name": feature, "display_name": feature.replace("_", " ").title(), "unit": "model_feature"}
                for feature in FEATURES
            ],
            "metrics": {
                **overall,
                "train_passes": split.get("train_passes"),
                "test_passes": split.get("test_passes"),
            },
            "split": split,
            "metadata": self.metadata,
        }
