"""Legacy routes plus additive compatibility endpoints."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, HTTPException, Query, Request

from ..config import LinkBudgetConfig
from ..services.legacy import live_orbit, simulate_pass, simulate_test_pass
from ..services.catalog import link_budget_provenance, resolve_link_budget
from ..services.ranker import FEATURES
from .common import not_found, services_from
from .schemas import AnalyzeRequest, ExplainRequest


router = APIRouter()


def _render_facts(facts: list[dict[str, Any]]) -> str:
    rendered: list[str] = []
    for fact in facts:
        text = fact.get("text") or fact.get("rendered")
        if text:
            rendered.append(str(text))
            continue
        feature = fact.get("feature")
        contribution = fact.get("contribution")
        if feature is not None and contribution is not None:
            rendered.append(f"{feature} contributed {float(contribution):.3f} to the ordinal rank.")
    return " ".join(rendered) if rendered else "No verified explanation facts were supplied."


def _tle_catalog_state(services) -> dict[str, Any]:
    return services.tle_store.catalog_health()


@router.get("/satellites")
def get_satellites(request: Request, q: str | None = Query(default=None), limit: int | None = Query(default=None, ge=1, le=10000)) -> dict[str, Any]:
    # Full-list behaviour is retained when q/limit are absent.
    services = services_from(request)
    names = [satellite.name for satellite in services.catalog.satellites()]
    if q:
        needle = q.strip().casefold()
        names = [name for name in names if needle in name.casefold()]
    if limit:
        names = names[: max(1, int(limit))]
    tle_state = _tle_catalog_state(services)
    return {"satellites": names, "degraded": tle_state["degraded"], "source": tle_state["source"]}


@router.post("/live-orbit")
def live_orbit_route(config: LinkBudgetConfig, request: Request) -> dict[str, Any]:
    services = services_from(request)
    try:
        resolved, station, satellite = resolve_link_budget(services.catalog, config)
        provenance = link_budget_provenance(config, resolved, station, satellite, services.catalog.config_path)
        return live_orbit(services, resolved, provenance=provenance)
    except ValueError as error:
        raise not_found(str(error), "SATELLITE_NOT_FOUND") from error
    except KeyError as error:
        raise not_found(str(error), "SATELLITE_NOT_FOUND") from error


@router.post("/simulate-pass")
def simulate_pass_route(config: LinkBudgetConfig, request: Request) -> dict[str, Any]:
    services = services_from(request)
    try:
        resolved, station, satellite = resolve_link_budget(services.catalog, config)
        provenance = link_budget_provenance(config, resolved, station, satellite, services.catalog.config_path)
        return simulate_pass(services, resolved, provenance=provenance)
    except ValueError as error:
        raise not_found(str(error), "SATELLITE_NOT_FOUND") from error
    except KeyError as error:
        raise not_found(str(error), "SATELLITE_NOT_FOUND") from error
    except LookupError as error:
        raise not_found(str(error), "NO_PASS_FOUND") from error


@router.post("/simulate-test-pass")
def simulate_test_pass_route(request: Request, pass_id: str | None = Query(default=None)) -> dict[str, Any]:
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
    names = [satellite.name for satellite in services.catalog.satellites()]
    if q:
        needle = q.strip().casefold()
        names = [name for name in names if needle in name.casefold()]
    tle_state = _tle_catalog_state(services)
    return {
        "satellites": names[: max(1, int(limit))],
        "degraded": tle_state["degraded"],
        "source": tle_state["source"],
    }


@router.get("/api/health/ingest")
def ingest_health(request: Request) -> dict[str, Any]:
    """Report the last scheduled refresh of every live input.

    Provenance tells a user their current answer is degraded; this tells an
    operator why the last refresh failed, which is a different question.
    """

    refresher = getattr(request.app.state, "refresher", None)
    if refresher is None:
        return {"enabled": False, "running": False, "detail": "No background refresher is configured."}
    return refresher.status()


@router.post("/api/tle/refresh")
def refresh_tles(request: Request) -> dict[str, Any]:
    """Force-refresh every active catalog satellite through Celestrak/cache."""

    services = services_from(request)
    return services.tle_store.refresh_catalog()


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
    services = services_from(request)
    return [station.to_dict() for station in services.catalog.stations()]


@router.get("/api/mission-config")
def mission_config(request: Request) -> dict[str, Any]:
    """Stations, satellites, and their RF parameters for client consumers."""

    services = services_from(request)
    return services.catalog.mission_config()


@router.post("/api/analyze")
def analyze(config: AnalyzeRequest, request: Request) -> dict[str, Any]:
    # Keep the historical analyzer URL as an adapter over the pass-ranking
    # pipeline so existing clients can migrate without a second implementation.
    return simulate_pass_route(config, request)


@router.post("/api/explain")
def explain(payload: ExplainRequest, request: Request) -> dict[str, Any]:
    del request
    if payload.facts:
        rendered = _render_facts(payload.facts)
        return {"explains": "pairwise_rank", "facts": payload.facts, "text": rendered, "narrative": rendered, "shap_receipt": {"base_value": payload.base_value or 0.0, "additive_contributions": payload.additive_contributions}}
    contributions = payload.additive_contributions
    positive = [item for item in contributions if float(item.get("contribution", 0.0)) >= 0]
    negative = [item for item in contributions if float(item.get("contribution", 0.0)) < 0]
    text = f"The pairwise rank starts from {payload.base_value or 0.0:.3f}; {len(positive)} factors increase it and {len(negative)} factors reduce it."
    return {"explains": "pairwise_rank", "text": text, "narrative": text, "shap_receipt": {"base_value": payload.base_value or 0.0, "additive_contributions": contributions, "llm_explanation": text}}


@router.post("/api/explain-narrative")
def explain_narrative(payload: ExplainRequest, request: Request) -> dict[str, Any]:
    services = services_from(request)
    facts = payload.facts
    rendered = _render_facts(facts)
    if not payload.additive_contributions:
        return {"text": rendered, "source": "deterministic_template", "status": "skipped", "facts": facts}

    narrative = services.gemini.explain_rank_decision(
        satellite_name=payload.satellite_name,
        pass_id=payload.pass_id,
        minute_offset=payload.minute_offset,
        timestamp=payload.timestamp,
        rank_score=payload.rank_score,
        base_value=payload.base_value or 0.0,
        contributions=payload.additive_contributions,
        runner_up=payload.runner_up,
    )
    return {
        "text": narrative.text or rendered,
        "source": narrative.provider or "deterministic_template",
        "status": narrative.status,
        "error": narrative.error,
        "facts": facts,
    }


@router.get("/model-info")
def model_info(request: Request) -> dict[str, Any]:
    services = services_from(request)
    if services.ranker is not None:
        return services.ranker.info()
    return {
        "model_version": "physics-fallback",
        "status": getattr(services, "ranker_status", "fallback"),
        "artifact_path": services.settings.ranker_path,
        "features": [{"name": feature, "display_name": feature.replace("_", " ").title(), "unit": "model_feature"} for feature in FEATURES],
        "metrics": {},
        "split": {},
        "metadata": {},
        "message": services.ranker_error or "The pairwise ranker is unavailable.",
    }
