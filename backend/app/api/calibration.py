"""Replay, calibration, and evaluation endpoints."""

from __future__ import annotations

from fastapi import APIRouter, Request

from ..services.baselines import deterministic_p50, fifo, priority_greedy
from ..ml.realizations import sample_realisation
from ..utils import utc_now
from .common import not_found, services_from
from .schemas import RealisationRequest, ReplayPassRequest, ReplayScenarioRequest


router = APIRouter(prefix="/api", tags=["replay"])


@router.post("/replay/pass/{contact_id}")
def replay_pass(contact_id: str, request: Request, payload: ReplayPassRequest | None = None) -> dict:
    services = services_from(request)
    payload = payload or ReplayPassRequest()
    try:
        return services.replay.replay_pass(
            contact_id,
            plan_id=payload.plan_id,
            factor=payload.factor,
            outage=payload.outage,
            scripted_capacity=payload.scripted_capacity,
            seed=payload.seed,
        )
    except KeyError as error:
        raise not_found(str(error), "REPLAY_NOT_FOUND") from error


@router.post("/replay/scenario")
def replay_scenario(payload: ReplayScenarioRequest, request: Request) -> dict:
    try:
        return services_from(request).replay.scenario(payload.name, payload.contact_id, payload.plan_id)
    except KeyError as error:
        raise not_found(str(error), "REPLAY_NOT_FOUND") from error
    except ValueError as error:
        raise not_found(str(error), "SCENARIO_NOT_FOUND") from error


@router.get("/calibration")
def calibration(request: Request) -> dict:
    return services_from(request).calibration.report()


@router.get("/evaluation/baselines")
def baselines(request: Request) -> dict:
    services = services_from(request)
    plan = services.plans.current()
    products = services.products.list()
    if plan is None:
        return {"fifo": {"allocations": 0}, "priority_greedy": {"allocations": 0}, "p50_scheduler": {"allocations": 0}}
    contacts = services.contacts.list(plan.horizon_start, plan.horizon_end)
    forecasts = services.forecaster.forecast_many(contacts)
    return {
        "fifo": {"allocations": len(fifo(products, contacts, forecasts))},
        "priority_greedy": {"allocations": len(priority_greedy(products, contacts, forecasts, utc_now()))},
        "p50_scheduler": {"allocations": len(deterministic_p50(products, contacts, forecasts, utc_now()))},
    }


@router.post("/replay/realisation")
def realisation(payload: RealisationRequest, request: Request) -> dict:
    services = services_from(request)
    plan = services.plans.get(payload.plan_id) if payload.plan_id else services.plans.current()
    if plan is None:
        raise not_found("No plan is available for realisation sampling.", "PLAN_NOT_FOUND")
    contacts = services.contacts.list(plan.horizon_start, plan.horizon_end)
    forecasts = services.forecaster.forecast_many(contacts)
    stations = {station["id"]: station for station in services.contacts.stations()}
    trace = sample_realisation(contacts, forecasts, stations=stations, seed=payload.seed, correlation=payload.correlation)
    return {"plan_id": plan.id, "actual_bytes": dict(trace), "trace": trace.metadata, "seed": payload.seed, "correlation": payload.correlation}
