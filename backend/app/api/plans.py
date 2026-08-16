"""Planning, certificate, and explanation endpoints."""

from __future__ import annotations

from datetime import timedelta
from typing import Any

from fastapi import APIRouter, Request

from ..domain.models import Product
from ..domain.value import value_density
from ..utils import parse_datetime, sha256_json, stable_id, utc_now
from .common import bad_request, not_found, services_from
from .schemas import PlanSolveRequest, WhatIfRequest, WhyNotRequest


router = APIRouter(prefix="/api/plan", tags=["planning"])


def _scope(services: Any, payload: PlanSolveRequest | None = None):
    payload = payload or PlanSolveRequest()
    start = parse_datetime(payload.horizon_start) if payload.horizon_start else utc_now()
    end = parse_datetime(payload.horizon_end) if payload.horizon_end else start + timedelta(hours=services.settings.horizon_hours)
    products = services.products.list()
    if payload.product_ids is not None:
        requested = set(payload.product_ids)
        products = [product for product in products if product.id in requested]
    names = payload.satellite_names
    if not names:
        names = []
        for product in products:
            match = services.tle_store.by_norad(product.satellite_norad)
            if match and match[0] not in names:
                names.append(match[0])
        if not names:
            names = services.tle_store.names(limit=2)
    contacts = services.contacts.ensure_horizon(start, end, names, payload.station_ids)
    forecasts = services.forecaster.forecast_many(contacts)
    stations = services.contacts.stations(payload.station_ids)
    return start, end, products, contacts, forecasts, stations


def _certificate(services: Any, plan: Any, products: list[Product], contacts: list[Any], stations: list[dict[str, Any]]) -> dict[str, Any]:
    products_hash = sha256_json([product.to_dict() for product in products])
    stations_hash = sha256_json(stations)
    contact_hash = sha256_json([contact.to_dict() for contact in contacts])
    plan.certificate = {
        "plan_id": plan.id,
        "inputs": {
            "products_hash": products_hash,
            "stations_hash": stations_hash,
            "contact_set_hash": contact_hash,
            "product_ids": [product.id for product in products],
            "contact_ids": [contact.id for contact in contacts],
        },
        "models": {"snr_residual": services.forecaster.model_version, "capacity_bridge": "physics-bridge-v1"},
        "solver": {
            "engine": "cp-sat" if plan.solver_status in {"OPTIMAL", "FEASIBLE"} else "deterministic-greedy",
            "version": "optional-ortools" if plan.solver_status in {"OPTIMAL", "FEASIBLE"} else "stdlib-fallback",
            "seed": services.settings.solver_seed,
            "status": plan.solver_status,
            "objective": plan.objective_value,
        },
        "monte_carlo": {"n": services.settings.monte_carlo_trials, "seed": services.settings.monte_carlo_seed},
        "realisation_sampler": {"version": "d4-correlated-v1", "default_seed": services.settings.monte_carlo_seed, "correlation": 0.7},
        "code_commit": "workspace",
    }
    return plan.certificate


def _persist_plan(services: Any, plan: Any, products: list[Product], contacts: list[Any], stations: list[dict[str, Any]], publish: bool) -> dict[str, Any]:
    facts = services.explanations.build_facts(plan, products, contacts, {contact.id: services.forecaster.forecast(contact) for contact in contacts})
    plan.explanations = facts
    _certificate(services, plan, products, contacts, stations)
    services.plans.save(plan)
    for product in products:
        if any(item.product_id == product.id for item in plan.allocations):
            product.state = "scheduled" if product.delivered_bytes == 0 else product.state
            services.products.save(product)
    commitments = services.commitments.publish(plan, products) if publish else []
    event = {
        "plan_id": plan.id,
        "solver_status": plan.solver_status,
        "objective_value": plan.objective_value,
        "allocation_count": len(plan.allocations),
        "commitment_count": len(commitments),
    }
    services.db.execute("INSERT INTO domain_events(at,type,payload_json) VALUES(?,?,?)", (utc_now().isoformat(), "plan.solved", services.db.dumps(event)))
    return {"plan": plan, "commitments": commitments, "facts": facts}


@router.post("/solve")
def solve_plan(request: Request, payload: PlanSolveRequest | None = None) -> dict[str, Any]:
    services = services_from(request)
    payload = payload or PlanSolveRequest()
    start, end, products, contacts, forecasts, stations = _scope(services, payload)
    plan_id = stable_id("PLN", start.isoformat(), end.isoformat(), ",".join(product.id for product in products), utc_now().isoformat(), length=16)
    plan, confidence, escalation_events = services.reliability.plan_with_confidence(
        products, contacts, forecasts, stations, start, end, plan_id
    )
    plan.confidence = confidence
    result = _persist_plan(services, plan, products, contacts, stations, payload.publish)
    return {
        "plan_id": plan.id,
        "status": plan.solver_status,
        "objective_value": plan.objective_value,
        "allocation_count": len(plan.allocations),
        "confidence": confidence,
        "commitments": [commitment.to_dict() for commitment in result["commitments"]],
        "escalation_events": escalation_events,
    }


@router.get("/current")
def current_plan(request: Request) -> dict[str, Any]:
    services = services_from(request)
    plan = services.plans.current()
    if plan is None:
        raise not_found("No plan has been solved yet.", "PLAN_NOT_FOUND")
    result = plan.to_dict()
    result["commitments"] = [item.to_dict() for item in services.commitments.list() if item.plan_id == plan.id]
    return result


@router.post("/reproduce")
def reproduce_plan(payload: dict[str, Any], request: Request) -> dict[str, Any]:
    services = services_from(request)
    plan_id = payload.get("plan_id") or (payload.get("certificate") or {}).get("plan_id")
    original = services.plans.get(str(plan_id)) if plan_id else None
    if original is None:
        raise not_found("The requested plan certificate was not found.", "PLAN_NOT_FOUND")
    products = [product for product in services.products.list() if product.id in original.certificate.get("inputs", {}).get("product_ids", [])]
    contacts = [contact for contact in services.contacts.list() if contact.id in original.certificate.get("inputs", {}).get("contact_ids", [])]
    forecasts = services.forecaster.forecast_many(contacts)
    stations = services.contacts.stations()
    reproduced = services.planner.solve(products, contacts, forecasts, stations, original.horizon_start, original.horizon_end, plan_id=original.id)
    reproduced.confidence = original.confidence
    reproduced.certificate = original.certificate
    return {"plan_id": original.id, "byte_identical_allocations": [item.to_dict() for item in reproduced.allocations] == [item.to_dict() for item in original.allocations], "plan": reproduced.to_dict()}


@router.get("/{plan_id}")
def get_plan(plan_id: str, request: Request) -> dict[str, Any]:
    services = services_from(request)
    plan = services.plans.get(plan_id)
    if plan is None:
        raise not_found(f"Plan '{plan_id}' was not found.", "PLAN_NOT_FOUND")
    result = plan.to_dict()
    result["commitments"] = [item.to_dict() for item in services.commitments.list() if item.plan_id == plan.id]
    return result


@router.get("/{plan_id}/timeline")
def plan_timeline(plan_id: str, request: Request) -> dict[str, Any]:
    services = services_from(request)
    plan = services.plans.get(plan_id)
    if plan is None:
        raise not_found(f"Plan '{plan_id}' was not found.", "PLAN_NOT_FOUND")
    contacts = {allocation.contact_id: services.contacts.get(allocation.contact_id) for allocation in plan.allocations}
    products_by_id = {product.id: product for product in services.products.list()}
    timelines = []
    normalized_contacts = []
    for contact_id, contact in sorted(contacts.items(), key=lambda item: item[1].aos if item[1] else utc_now()):
        if contact is None:
            continue
        forecast = services.forecaster.forecast(contact)
        items = [item.to_dict() for item in plan.allocations if item.contact_id == contact_id]
        committed_cut = sum(item["committed_bytes"] for item in items)
        flex_cut = sum(item["flex_bytes"] for item in items)
        timeline_item = {"contact": contact.to_dict(), "forecast": forecast.to_dict(), "allocations": items, "cut_lines": {"committed_bytes": committed_cut, "flex_bytes": flex_cut}}
        timelines.append(timeline_item)
        playlist = []
        cumulative = 0
        for allocation in items:
            product = products_by_id.get(str(allocation["product_id"]))
            total = int(allocation.get("total_bytes", allocation.get("committed_bytes", 0) + allocation.get("flex_bytes", 0)))
            cumulative += total
            playlist.append({
                "product_id": allocation["product_id"],
                "product_name": product.name if product else allocation["product_id"],
                "committed_mb": round(float(allocation.get("committed_bytes", 0)) / 1e6, 3),
                "flex_mb": round(float(allocation.get("flex_bytes", 0)) / 1e6, 3),
                "role": allocation.get("role", "primary"),
                "order_index": int(allocation.get("order_index", 0)),
                "drops_below_capacity_fraction": round(min(1.0, cumulative / max(1, forecast.p50_bytes)), 3) if forecast.p50_bytes else None,
            })
        normalized_contacts.append({
            "contact_id": contact.id,
            "station_id": contact.station_id,
            "satellite_norad": contact.satellite_norad,
            "aos": contact.aos.isoformat(),
            "los": contact.los.isoformat(),
            "capacity": {"p10_mb": round(forecast.p10_bytes / 1e6, 3), "p50_mb": round(forecast.p50_bytes / 1e6, 3), "p90_mb": round(forecast.p90_bytes / 1e6, 3)},
            "outage_probability": forecast.outage_probability,
            "playlist": playlist,
            "cut_lines": {"committed_mb": round(committed_cut / 1e6, 3), "flex_mb": round(flex_cut / 1e6, 3)},
        })
    return {"plan_id": plan.id, "horizon_start": plan.horizon_start.isoformat(), "horizon_end": plan.horizon_end.isoformat(), "timeline": timelines, "contacts": normalized_contacts}


@router.get("/{plan_id}/explanations")
def plan_explanations(plan_id: str, request: Request) -> dict[str, Any]:
    services = services_from(request)
    plan = services.plans.get(plan_id)
    if plan is None:
        raise not_found(f"Plan '{plan_id}' was not found.", "PLAN_NOT_FOUND")
    narrative = services.explanations.render(plan.explanations)
    return {"plan_id": plan.id, "facts": plan.explanations, "text": narrative, "narrative": narrative, "source": "solver_artifacts"}


@router.post("/{plan_id}/why-not")
def why_not(plan_id: str, payload: WhyNotRequest, request: Request) -> dict[str, Any]:
    services = services_from(request)
    plan = services.plans.get(plan_id)
    product = services.products.get(payload.product_id)
    if plan is None:
        raise not_found(f"Plan '{plan_id}' was not found.", "PLAN_NOT_FOUND")
    if product is None:
        raise not_found(f"Product '{payload.product_id}' was not found.", "PRODUCT_NOT_FOUND")
    contacts = services.contacts.list(plan.horizon_start, plan.horizon_end)
    forecasts = services.forecaster.forecast_many(contacts)
    return services.explanations.why_not(product, plan, services.products.list(), contacts, forecasts)


@router.post("/{plan_id}/whatif")
def what_if(plan_id: str, request: Request, payload: WhatIfRequest | None = None) -> dict[str, Any]:
    services = services_from(request)
    payload = payload or WhatIfRequest()
    original = services.plans.get(plan_id)
    if original is None:
        raise not_found(f"Plan '{plan_id}' was not found.", "PLAN_NOT_FOUND")
    products = services.products.list()
    target = next((product for product in products if product.id == payload.product_id), None) if payload.product_id else None
    if payload.product_id and target is None:
        raise not_found(f"Product '{payload.product_id}' was not found.", "PRODUCT_NOT_FOUND")
    if target:
        if payload.priority is not None:
            target.priority = payload.priority
        if payload.required_confidence is not None:
            target.required_confidence = payload.required_confidence
        if payload.deadline is not None:
            target.deadline = payload.deadline
        if payload.splittable is not None:
            target.splittable = payload.splittable
    contacts = services.contacts.list(original.horizon_start, original.horizon_end)
    forecasts = services.forecaster.forecast_many(contacts)
    stations = services.contacts.stations()
    alternative = services.planner.solve(products, contacts, forecasts, stations, original.horizon_start, original.horizon_end, plan_id=f"{original.id}-whatif")
    original_pairs = {(item.product_id, item.contact_id, item.role, item.total_bytes) for item in original.allocations}
    alternative_pairs = {(item.product_id, item.contact_id, item.role, item.total_bytes) for item in alternative.allocations}
    return {"plan_id": plan_id, "whatif": alternative.to_dict(), "added": sorted(alternative_pairs - original_pairs), "removed": sorted(original_pairs - alternative_pairs), "published": False}


@router.get("/{plan_id}/certificate")
def plan_certificate(plan_id: str, request: Request) -> dict[str, Any]:
    plan = services_from(request).plans.get(plan_id)
    if plan is None:
        raise not_found(f"Plan '{plan_id}' was not found.", "PLAN_NOT_FOUND")
    return plan.certificate


@router.get("/{plan_id}/alternatives")
def plan_alternatives(plan_id: str, request: Request, k: int = 3) -> dict[str, Any]:
    services = services_from(request)
    original = services.plans.get(plan_id)
    if original is None:
        raise not_found(f"Plan '{plan_id}' was not found.", "PLAN_NOT_FOUND")
    products = services.products.list()
    contacts = services.contacts.list(original.horizon_start, original.horizon_end)
    forecasts = services.forecaster.forecast_many(contacts)
    stations = services.contacts.stations()
    alternatives = []
    for index, mode in enumerate(["p10", "p50"][: max(1, min(2, k))]):
        alternative = services.planner.solve(products, contacts, forecasts, stations, original.horizon_start, original.horizon_end, plan_id=f"{plan_id}-alt-{mode}", mode=mode)
        alternatives.append({"mode": mode, "objective_value": alternative.objective_value, "objective_delta": round(alternative.objective_value - original.objective_value, 4), "allocations": [item.to_dict() for item in alternative.allocations]})
    return {"plan_id": plan_id, "alternatives": alternatives}
