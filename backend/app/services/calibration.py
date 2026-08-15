"""Reliability diagram and Brier score over closed commitments."""

from __future__ import annotations

from collections import defaultdict
from typing import Any

from ..db import Database


class CalibrationService:
    def __init__(self, db: Database) -> None:
        self.db = db

    def report(self) -> dict[str, Any]:
        rows = self.db.query_all("SELECT promised_confidence,status FROM commitments WHERE status IN ('met','missed')")
        if not rows:
            return {"reliability_diagram": [], "brier_score": None, "closed_commitments": 0}
        bins: dict[int, list[int]] = defaultdict(list)
        brier_terms: list[float] = []
        for row in rows:
            confidence = float(row["promised_confidence"])
            observed = 1 if row["status"] == "met" else 0
            bucket = min(9, max(0, int(confidence * 10)))
            bins[bucket].append(observed)
            brier_terms.append((confidence - observed) ** 2)
        diagram = []
        for bucket in sorted(bins):
            observations = bins[bucket]
            diagram.append(
                {
                    "bin": bucket,
                    "predicted_confidence": (bucket + 0.5) / 10.0,
                    "observed_hit_rate": sum(observations) / len(observations),
                    "count": len(observations),
                }
            )
        return {
            "reliability_diagram": diagram,
            "brier_score": sum(brier_terms) / len(brier_terms),
            "closed_commitments": len(rows),
        }

