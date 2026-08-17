"""Server-sent streams for live orbit positions."""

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

    return StreamingResponse(
        events(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache, no-transform", "Connection": "keep-alive", "X-Accel-Buffering": "no"},
    )


@router.get("/api/stream/position")
async def position_stream(request: Request, config: LinkBudgetConfig = Depends()) -> StreamingResponse:
    return await live_orbit_stream(request, config)
