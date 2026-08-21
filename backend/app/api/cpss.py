"""HTTP surface for CPSS fleet scheduling.

Exposes the operator profile, the policy warm-up state, and a server-sent
stream of scheduling decisions. Loading the policy is deliberately slow the
first time, so ``/status`` is designed to be polled while the client renders a
warm-up state, and the stream itself reports its progress before the first
decision frame arrives.
"""

from __future__ import annotations

import asyncio
import json
from datetime import datetime, timezone
from typing import Any

from fastapi import APIRouter, HTTPException, Query, Request
from fastapi.responses import StreamingResponse

from ..services.cpss import SchedulingRun
from ..services.profiles import seeded_at
from .common import services_from

router = APIRouter(prefix="/api/cpss", tags=["cpss"])


def _runtime(request: Request):
    runtime = getattr(request.app.state, "cpss_runtime", None)
    if runtime is None:
        raise HTTPException(status_code=503, detail="CPSS runtime is not configured.")
    return runtime


def _profile_or_404(services, profile_id: str | None):
    resolved = (profile_id or services.settings.cpss_profile_id).strip()
    profile = services.profiles.get(resolved)
    if profile is None:
        raise HTTPException(status_code=404, detail=f"Unknown profile '{resolved}'.")
    if not profile.satellites:
        raise HTTPException(status_code=409, detail=f"Profile '{resolved}' has no satellites attached.")
    return profile


def _serialise(payload: Any) -> str:
    return json.dumps(payload, separators=(",", ":"), default=str)


@router.get("/status")
def status(request: Request) -> dict[str, Any]:
    """Warm-up state of the policy plus the configuration it will run under."""
    services = services_from(request)
    runtime = _runtime(request)
    settings = services.settings
    generated = seeded_at(settings.cpss_fleet_seed_path)
    return {
        "runtime": runtime.describe(),
        "fleet_seed_error": services.fleet_seed_error,
        "fleet_seeded_at": generated.isoformat() if generated else None,
        "profiles": services.profiles.list_ids(),
        "configuration": {
            "profile_id": settings.cpss_profile_id,
            "step_seconds": settings.cpss_step_seconds,
            "stream_steps": settings.cpss_stream_steps,
            "stream_interval_s": settings.cpss_stream_interval_s,
            "isl_range_km": settings.cpss_isl_range_km,
            "elevation_threshold_deg": settings.cpss_gs_elevation_deg,
            "battery_max_wh": settings.cpss_battery_max_wh,
            "energy_penalty_lambda": settings.cpss_lambda,
            "device": settings.cpss_device,
            # The corrected environment the served checkpoint expects. Reported
            # because these are contract values: a page that showed gate
            # probabilities without saying which channel model produced them
            # is how the frozen-gate defect went unnoticed.
            "channel_model": "link_budget",
            "link_bandwidth_hz": settings.cpss_link_bandwidth_hz,
            "decode_required_snr_db": settings.cpss_decode_required_snr_db,
            "gs_sync_delay_steps": settings.cpss_gs_sync_delay_steps,
            "novelty_history_steps": settings.cpss_novelty_history_steps,
            "demand_requests": settings.cpss_demand_requests,
            "demand_footprint_deg": settings.cpss_demand_footprint_deg,
            "seed": settings.cpss_seed,
        },
        "server_timestamp": datetime.now(timezone.utc).isoformat(),
    }


@router.post("/warmup")
async def warmup(request: Request) -> dict[str, Any]:
    """Force the policy to load, reporting the resulting state either way."""
    runtime = _runtime(request)
    try:
        await asyncio.to_thread(runtime.ensure_loaded)
    except Exception as error:
        return {"runtime": runtime.describe(), "error": str(error)}
    return {"runtime": runtime.describe(), "error": None}


@router.get("/profile")
def profile(request: Request, profile_id: str | None = Query(default=None)) -> dict[str, Any]:
    """The operator profile and the satellites attached to it."""
    services = services_from(request)
    resolved = _profile_or_404(services, profile_id)
    payload = resolved.as_dict()
    for entry in payload["satellites"]:
        try:
            entry["elements"] = services.tle_store.metadata(entry["name"])
        except KeyError:
            entry["elements"] = None
    return payload


@router.post("/rollout")
async def rollout(
    request: Request,
    steps: int = Query(default=120, ge=1, le=20_000),
    profile_id: str | None = Query(default=None),
) -> dict[str, Any]:
    """Run a fixed-length scheduling rollout and return the fleet report."""
    services = services_from(request)
    runtime = _runtime(request)
    resolved = _profile_or_404(services, profile_id)
    capped = min(int(steps), services.settings.cpss_max_steps)

    def execute() -> dict[str, Any]:
        run = SchedulingRun(runtime, resolved, services.tle_store, max_steps=capped)
        for _ in run.frames():
            pass
        return run.report()

    try:
        return await asyncio.to_thread(execute)
    except FileNotFoundError as error:
        raise HTTPException(status_code=503, detail=str(error)) from error
    except ValueError as error:
        raise HTTPException(status_code=409, detail=str(error)) from error


@router.get("/stream")
async def stream(
    request: Request,
    steps: int | None = Query(default=None, ge=1, le=20_000),
    interval: float | None = Query(default=None, ge=0.0, le=10.0),
    profile_id: str | None = Query(default=None),
) -> StreamingResponse:
    """Stream scheduling decisions for the fleet as they are computed.

    Emits ``phase`` events while the policy warms up so the client can show
    real progress, then one ``frame`` event per decision step, and a final
    ``report`` event carrying the per-satellite totals.
    """
    services = services_from(request)
    runtime = _runtime(request)
    resolved = _profile_or_404(services, profile_id)
    settings = services.settings
    total_steps = min(int(steps or settings.cpss_stream_steps), settings.cpss_max_steps)
    delay = settings.cpss_stream_interval_s if interval is None else float(interval)

    async def events():
        yield "retry: 3000\n\n"

        def phase(name: str, detail: str) -> str:
            payload = {
                "phase": name,
                "detail": detail,
                "runtime": runtime.describe(),
                "server_timestamp": datetime.now(timezone.utc).isoformat(),
            }
            return f"event: phase\ndata: {_serialise(payload)}\n\n"

        yield phase("loading", "Loading the scheduling policy and value-of-information grid.")
        try:
            await asyncio.to_thread(runtime.ensure_loaded)
        except Exception as error:
            yield f"event: failed\ndata: {_serialise({'message': str(error)})}\n\n"
            return

        yield phase("propagating", "Propagating fleet elements to the current epoch.")
        try:
            run = await asyncio.to_thread(
                SchedulingRun, runtime, resolved, services.tle_store, max_steps=total_steps
            )
        except Exception as error:
            yield f"event: failed\ndata: {_serialise({'message': str(error)})}\n\n"
            return

        yield f"event: started\ndata: {_serialise({'profile': resolved.as_dict(), 'steps': total_steps, 'step_seconds': run.environment.step_seconds})}\n\n"

        while run.environment.step_index < total_steps:
            if await request.is_disconnected():
                return
            try:
                frame = await asyncio.to_thread(run.step)
            except Exception as error:
                yield f"event: failed\ndata: {_serialise({'message': str(error)})}\n\n"
                return
            yield f"id: {frame['step']}\nevent: frame\ndata: {_serialise(frame)}\n\n"
            if delay > 0:
                await asyncio.sleep(delay)

        yield f"event: report\ndata: {_serialise(run.report())}\n\n"

    return StreamingResponse(
        events(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache, no-transform",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )
