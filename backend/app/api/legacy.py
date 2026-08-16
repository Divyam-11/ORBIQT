"""Legacy routes plus additive compatibility endpoints."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, HTTPException, Query, Request

from ..config import LinkBudgetConfig
from ..services.legacy import live_orbit, simulate_pass, simulate_test_pass
from .common import not_found, services_from
from .schemas import AnalyzeRequest, ExplainRequest


router = APIRouter()


@router.get("/satellites")
def get_satellites(request: Request, q: str | None = Query(default=None), limit: int | None = Query(default=None, ge=1, le=10000)) -> dict[str, Any]:
    # Full-list behaviour is retained when q/limit are absent.
    services = services_from(request)
    names = services.tle_store.names(q, limit)
    return {"satellites": names, "degraded": False, "source": "builtin_tle_snapshot"}


@router.post("/live-orbit")
def live_orbit_route(config: LinkBudgetConfig, request: Request) -> dict[str, Any]:
    services = services_from(request)
    try:
        return live_orbit(services, config)
    except ValueError as error:
        raise not_found(str(error), "SATELLITE_NOT_FOUND") from error
    except KeyError as error:
        raise not_found(str(error), "SATELLITE_NOT_FOUND") from error


@router.post("/simulate-pass")
def simulate_pass_route(config: LinkBudgetConfig, request: Request) -> dict[str, Any]:
    services = services_from(request)
    try:
        return simulate_pass(services, config)
    except ValueError as error:
        raise not_found(str(error), "SATELLITE_NOT_FOUND") from error
    except KeyError as error:
        raise not_found(str(error), "SATELLITE_NOT_FOUND") from error
    except LookupError as error:
        raise not_found(str(error), "NO_PASS_FOUND") from error


@router.post("/simulate-test-pass")
def simulate_test_pass_route(request: Request, pass_id: int | None = Query(default=None)) -> dict[str, Any]:
    services = services_from(request)
    try:
        return simulate_test_pass(services, pass_id)
    except FileNotFoundError as error:
        raise HTTPException(status_code=503, detail={"code": "TRAINING_DATA_MISSING", "message": str(error)}) from error
    except LookupError as error:
        raise not_found(str(error), "PASS_NOT_FOUND") from error


@router.get("/api/satellites/search")
def search_satellites(request: Request, q: str | None = Query(default=None), limit: int = Query(default=50, ge=1, le=10000)) -> dict[str, Any]:
    services = services_from(request)
    return {"satellites": services.tle_store.names(q, limit), "degraded": False}


@router.get("/api/tle/{norad}")
def tle_metadata(norad: int, request: Request) -> dict[str, Any]:
    services = services_from(request)
    match = services.tle_store.by_norad(norad)
    if match is None:
        raise not_found(f"No TLE snapshot is available for NORAD {norad}.", "TLE_NOT_FOUND")
    name, _ = match
    return services.tle_store.metadata(name)


@router.get("/api/stations")
def stations(request: Request) -> list[dict[str, Any]]:
    return services_from(request).contacts.station_response()


@router.post("/api/analyze")
def analyze(config: AnalyzeRequest, request: Request) -> dict[str, Any]:
    # The legacy analyzer is an additive adapter over the capacity-aware pass
    # pipeline; all original keys remain present.
    return simulate_pass_route(config, request)


@router.post("/api/explain")
def explain(payload: ExplainRequest, request: Request) -> dict[str, Any]:
    services = services_from(request)
    if payload.facts:
        rendered = services.explanations.render(payload.facts)
        return {"explains": "capacity_forecast", "facts": payload.facts, "text": rendered, "narrative": rendered, "shap_receipt": {"base_value": payload.base_value or 0.0, "additive_contributions": payload.additive_contributions}}
    contributions = payload.additive_contributions
    positive = [item for item in contributions if float(item.get("contribution", 0.0)) >= 0]
    negative = [item for item in contributions if float(item.get("contribution", 0.0)) < 0]
    text = f"The capacity forecast starts from {payload.base_value or 0.0:.3f}; {len(positive)} factors increase it and {len(negative)} factors reduce it."
    return {"explains": "capacity_forecast", "text": text, "narrative": text, "shap_receipt": {"base_value": payload.base_value or 0.0, "additive_contributions": contributions, "llm_explanation": text}}


@router.post("/api/explain-narrative")
def explain_narrative(payload: ExplainRequest, request: Request) -> dict[str, Any]:
    services = services_from(request)
    facts = payload.facts
    rendered = services.explanations.render(facts) if facts else "No verified explanation facts were supplied."
    return {"text": rendered, "source": "deterministic_template", "facts": facts}


@router.get("/model-info")
def model_info(request: Request) -> dict[str, Any]:
    services = services_from(request)
    served = services.forecaster.model_info()
    latest = services.registry.latest("snr_residual")
    served_metadata = served.get("metadata", {})
    metrics = (latest or {}).get("metrics", {}) or served_metadata.get("metrics", {})
    encoder_columns = served_metadata.get("feature_encoder", {}).get("columns", []) if isinstance(served_metadata, dict) else []
    feature_names = encoder_columns or ["elevation_deg", "slant_range_km", "rain_rate_mm_h", "station_id"]
    split = served_metadata.get("split", {}) if isinstance(served_metadata, dict) else {}
    return {
        "model_version": served["model_version"],
        "trained_at": (latest or {}).get("trained_at") or served_metadata.get("trained_at"),
        "best_iteration": None,
        "features": [{"name": name, "display_name": name.replace("_", " ").title(), "unit": "model_feature"} for name in feature_names],
        "metrics": {
            **metrics,
            "forecast_mae_bytes": metrics.get("forecast_mae_bytes"),
            "snr_residual_mae_db": metrics.get("residual_mae_db"),
            "baselines": metrics.get("baselines", {"physics_only": {"status": "active"}, "p50_scheduler": {"status": "available"}}),
        },
        "split": {"method": split.get("method", "grouped_chronological"), "station_holdout": True, "details": split},
        "data_window": {"start": split.get("date_start"), "end": split.get("date_end")},
        "serving": served,
    }
