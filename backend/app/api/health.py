"""Lightweight process and local-dependency health endpoints."""

from __future__ import annotations

from pathlib import Path

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse


router = APIRouter(tags=["health"])


@router.get("/health/live")
def liveness() -> dict[str, str]:
    """Report that the HTTP application can answer requests."""

    return {"status": "live"}


@router.get("/health/ready")
def readiness(request: Request) -> JSONResponse:
    """Check only required local serving dependencies; never contact providers."""

    services = getattr(request.app.state, "services", None)
    database_ready = False
    ranker_ready = False
    historical_dataset = "unknown"

    if services is not None:
        try:
            database_ready = services.db.query_one("SELECT 1") is not None
        except Exception:
            database_ready = False
        ranker_ready = getattr(services, "ranker", None) is not None

        dataset_path = getattr(getattr(services, "settings", None), "dataset_path", None)
        if dataset_path:
            try:
                historical_dataset = "present" if Path(dataset_path).is_file() else "missing"
            except (OSError, TypeError, ValueError):
                historical_dataset = "unavailable"

    checks = {
        "database": "ok" if database_ready else "unavailable",
        "ranker": "loaded" if ranker_ready else "unavailable",
    }
    ready = database_ready and ranker_ready
    return JSONResponse(
        status_code=200 if ready else 503,
        content={
            "status": "ready" if ready else "not_ready",
            "checks": checks,
            "historical_dataset": historical_dataset,
        },
    )
