"""Small model registry facade used by certificates and diagnostics."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from ..db import Database
from ..utils import utc_now


class ModelRegistry:
    def __init__(self, db: Database) -> None:
        self.db = db

    def pin(self, model_id: str, kind: str, metrics: dict[str, Any], artifact_path: str | None = None) -> None:
        self.db.execute(
            "INSERT OR REPLACE INTO model_versions(id,kind,trained_at,metrics_json,artifact_path) VALUES(?,?,?,?,?)",
            (model_id, kind, utc_now().isoformat(), self.db.dumps(metrics), artifact_path),
        )

    def latest(self, kind: str) -> dict[str, Any] | None:
        import json

        row = self.db.query_one("SELECT * FROM model_versions WHERE kind=? ORDER BY trained_at DESC LIMIT 1", (kind,))
        if row is None:
            return None
        try:
            metrics = json.loads(row["metrics_json"] or "{}")
        except (TypeError, ValueError):
            metrics = {}
        return {"id": row["id"], "kind": row["kind"], "trained_at": row["trained_at"], "metrics": metrics, "artifact_path": row["artifact_path"]}

