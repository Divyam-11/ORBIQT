"""Legacy orbit SSE and plan-operation SSE."""

from __future__ import annotations

import asyncio
import json
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, Request
from fastapi.responses import StreamingResponse

from ..config import LinkBudgetConfig
from ..services.legacy import live_orbit
from .common import services_from


router = APIRouter()


@router.get("/live-orbit/stream")
async def live_orbit_stream(request: Request, config: LinkBudgetConfig = Depends()) -> StreamingResponse:
    services = services_from(request)
    last_event_id = request.headers.get("last-event-id", "0")
    try:
        sequence = max(0, int(last_event_id))
    except ValueError:
        sequence = 0

    async def events():
        nonlocal sequence
        yield "retry: 2000\n\n"
        while True:
            if await request.is_disconnected():
                break
            try:
                payload = await asyncio.to_thread(live_orbit, services, config)
                sequence += 1
                envelope = {"sequence": sequence, "server_timestamp": datetime.now(timezone.utc).isoformat(), "data": payload}
                yield f"id: {sequence}\nevent: orbit\ndata: {json.dumps(envelope, separators=(',', ':'))}\n\n"
            except Exception as error:
                yield f"event: orbit-error\ndata: {json.dumps({'message': str(error), 'server_timestamp': datetime.now(timezone.utc).isoformat()}, separators=(',', ':'))}\n\n"
            await asyncio.sleep(5)
            yield ": heartbeat\n\n"

    return StreamingResponse(events(), media_type="text/event-stream", headers={"Cache-Control": "no-cache, no-transform", "Connection": "keep-alive", "X-Accel-Buffering": "no"})


@router.get("/api/stream/position")
async def position_stream(request: Request, config: LinkBudgetConfig = Depends()) -> StreamingResponse:
    return await live_orbit_stream(request, config)


@router.get("/api/stream/plan")
async def plan_stream(request: Request) -> StreamingResponse:
    services = services_from(request)

    async def events():
        sequence = 0
        domain_cursor = 0
        event_names = {
            "plan.solved": "plan.published",
            "plan.replan_requested": "plan.replan_requested",
            "pass.replayed": "pass.progress",
            "commitment.created": "commitment.published",
            "commitment.at_risk": "commitment.at_risk",
            "commitment.met": "commitment.met",
            "commitment.missed": "commitment.missed",
            "commitment.released": "commitment.released",
        }
        yield "retry: 2000\n\n"
        while True:
            if await request.is_disconnected():
                break
            sequence += 1
            rows = services.db.query_all("SELECT id,at,type,payload_json FROM domain_events WHERE id>? ORDER BY id LIMIT 100", (domain_cursor,))
            for row in rows:
                domain_cursor = int(row["id"])
                try:
                    event_payload = json.loads(row["payload_json"] or "{}")
                except (TypeError, ValueError):
                    event_payload = {}
                event_type = event_names.get(str(row["type"]), "plan.event")
                payload = {
                    **(event_payload if isinstance(event_payload, dict) else {}),
                    "sequence": sequence,
                    "event_id": domain_cursor,
                    "type": event_type,
                    "source_type": row["type"],
                    "server_timestamp": row["at"],
                }
                yield f"id: {sequence}\nevent: {event_type}\ndata: {json.dumps(payload, separators=(',', ':'))}\n\n"
                sequence += 1
            plan = services.plans.current()
            snapshot = {
                "sequence": sequence,
                "server_timestamp": datetime.now(timezone.utc).isoformat(),
                "type": "plan.snapshot",
                "plan_id": plan.id if plan else None,
                "status": plan.solver_status if plan else "empty",
                "confidence": plan.confidence if plan else {},
            }
            yield f"id: {sequence}\nevent: plan.snapshot\ndata: {json.dumps(snapshot, separators=(',', ':'))}\n\n"
            await asyncio.sleep(5)
            yield ": heartbeat\n\n"

    return StreamingResponse(events(), media_type="text/event-stream", headers={"Cache-Control": "no-cache, no-transform", "Connection": "keep-alive", "X-Accel-Buffering": "no"})
