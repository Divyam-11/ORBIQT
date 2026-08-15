"""Server-side inference history and browser-cache migration endpoints."""

from __future__ import annotations

import json
from typing import Any

from fastapi import APIRouter, Request
from pydantic import BaseModel, Field

from ..utils import utc_now
from .common import services_from


router = APIRouter(prefix="/api/inference", tags=["inference"])


class InferenceBackfillRequest(BaseModel):
    records: list[dict[str, Any]] = Field(default_factory=list)
    events: list[dict[str, Any]] = Field(default_factory=list)


def _json(value: Any) -> str:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), default=str)


@router.get("/history")
def history(request: Request, limit: int = 80) -> dict[str, Any]:
    services = services_from(request)
    safe_limit = max(1, min(int(limit), 320))
    record_rows = services.db.query_all(
        "SELECT payload_json FROM inference_history ORDER BY run_at DESC LIMIT ?",
        (safe_limit,),
    )
    event_rows = services.db.query_all(
        "SELECT payload_json FROM inference_events ORDER BY at DESC LIMIT ?",
        (max(safe_limit, 320 if safe_limit >= 80 else safe_limit * 4),),
    )
    records: list[dict[str, Any]] = []
    events: list[dict[str, Any]] = []
    for row in record_rows:
        try:
            payload = json.loads(row["payload_json"] or "{}")
        except (TypeError, ValueError):
            continue
        if isinstance(payload, dict):
            records.append(payload)
    for row in event_rows:
        try:
            payload = json.loads(row["payload_json"] or "{}")
        except (TypeError, ValueError):
            continue
        if isinstance(payload, dict):
            events.append(payload)
    return {"records": records, "events": events, "source": "server"}


@router.post("/backfill")
def backfill(payload: InferenceBackfillRequest, request: Request) -> dict[str, Any]:
    services = services_from(request)
    records = [record for record in payload.records if str(record.get("id", "")).strip()]
    events = [event for event in payload.events if str(event.get("id", "")).strip()]
    with services.db.transaction() as connection:
        for record in records:
            record_id = str(record["id"])
            run_at = str(record.get("runAt") or record.get("run_at") or utc_now().isoformat())
            satellite = str(record.get("satellite") or "unknown")
            connection.execute(
                "INSERT OR REPLACE INTO inference_history(id,run_at,satellite,payload_json) VALUES(?,?,?,?)",
                (record_id, run_at, satellite, _json(record)),
            )
        for item in events:
            event_id = str(item["id"])
            connection.execute(
                "INSERT OR REPLACE INTO inference_events(id,run_id,record_id,at,payload_json) VALUES(?,?,?,?,?)",
                (event_id, str(item.get("runId") or item.get("run_id") or "unknown"), item.get("recordId") or item.get("record_id"), str(item.get("at") or utc_now().isoformat()), _json(item)),
            )
    return {"stored_records": len(records), "stored_events": len(events), "source": "server"}
