"""Load and serve the quantile residual artifact produced by D1 training.

The runtime keeps physics as the safe default. A trained artifact is opt-in
through ``Settings.snr_model_dir`` (or ``ORBIQT_SNR_MODEL_DIR``), so a missing
or incompatible model never prevents the planner from producing a forecast.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pandas as pd

from .train_snr_residual import ConstantQuantileModel, FeatureEncoder, QuantileResidualModel, QUANTILES


class ResidualModelBundle:
    """A small adapter around three persisted residual quantile heads."""

    def __init__(self, directory: Path, model: QuantileResidualModel, metadata: dict[str, Any]) -> None:
        self.directory = directory
        self.model = model
        self.metadata = metadata
        self.model_version = str(metadata.get("model_version") or metadata.get("dataset_id") or f"d1-quantile-residual:{directory.name}")

    @classmethod
    def load(cls, directory: str | Path) -> "ResidualModelBundle | None":
        target = Path(directory)
        metadata_path = target / "metadata.json"
        if not target.is_dir() or not metadata_path.exists():
            return None
        try:
            metadata = json.loads(metadata_path.read_text(encoding="utf-8"))
            encoder_payload = metadata["feature_encoder"]
            encoder = FeatureEncoder(list(encoder_payload["columns"]), {str(key): float(value) for key, value in encoder_payload["medians"].items()})
            models: dict[float, Any] = {}
            backends: list[str] = []
            for quantile in QUANTILES:
                path = target / f"residual_q{int(quantile * 100)}.json"
                if not path.exists():
                    return None
                models[quantile], backend = cls._load_head(path)
                backends.append(backend)
            model = QuantileResidualModel(models, encoder, backend=str(metadata.get("backend") or "xgboost"))
            metadata = {**metadata, "artifact_dir": str(target), "loaded_backends": backends}
            return cls(target, model, metadata)
        except Exception:
            # A partial artifact or unavailable optional ML runtime falls back
            # to physics in the caller.
            return None

    @staticmethod
    def _load_head(path: Path) -> tuple[Any, str]:
        try:
            payload = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            payload = {}
        if isinstance(payload, dict) and payload.get("backend") == "constant":
            return ConstantQuantileModel(float(payload.get("value", 0.0))), "constant_fallback"
        import xgboost as xgb

        model = xgb.XGBRegressor()
        model.load_model(str(path))
        return model, "xgboost_quantileerror"

    def predict_quantiles(self, frame: pd.DataFrame) -> pd.DataFrame:
        return self.model.predict_frame(frame)

    def info(self) -> dict[str, Any]:
        return {
            "loaded": True,
            "model_version": self.model_version,
            "artifact_dir": str(self.directory),
            "backend": self.model.backend,
            "quantiles": list(self.model.quantiles),
            "metadata": self.metadata,
        }
