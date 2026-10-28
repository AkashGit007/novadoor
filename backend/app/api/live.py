from __future__ import annotations

import asyncio
import json
from collections.abc import AsyncIterator

from fastapi import APIRouter, Depends, Request
from fastapi.responses import StreamingResponse

from .deps import AuthUser, current_user

router = APIRouter(prefix="/api", tags=["live"])
KEEPALIVE_S = 15.0


def format_sse(event: dict) -> str:
    return f"event: {event.get('type', 'message')}\ndata: {json.dumps(event, separators=(',', ':'))}\n\n"


async def event_stream(request: Request, queue: asyncio.Queue, broadcaster, keepalive_s: float = KEEPALIVE_S) -> AsyncIterator[str]:
    try:
        yield "retry: 3000\n\n: connected\n\n"
        while True:
            try:
                event = await asyncio.wait_for(queue.get(), timeout=keepalive_s)
            except asyncio.TimeoutError:
                if await request.is_disconnected():
                    break
                yield ": keepalive\n\n"          # keeps proxies from closing an idle connection
                continue
            yield format_sse(event)
    finally:
        broadcaster.unsubscribe(queue)


@router.get("/live")
async def live(request: Request, _: AuthUser = Depends(current_user)) -> StreamingResponse:
    """Server-Sent Events: a 'movement' or 'unknown' message the moment an event is stored.

    Browsers' EventSource can't send an Authorization header, so the dashboard reads this stream with fetch().
    """
    broadcaster = request.app.state.broadcaster
    queue = broadcaster.subscribe()
    return StreamingResponse(event_stream(request, queue, broadcaster), media_type="text/event-stream",
                             headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})
