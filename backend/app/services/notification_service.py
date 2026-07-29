"""Push updates to the reception dashboard. Stub uses an in-process pub/sub
dict keyed by residence_id; swap for Redis pub/sub or a message broker once
running more than one API process."""

import asyncio
import logging
import uuid
from collections import defaultdict

from fastapi import WebSocket

from app.models.checkin import CheckIn

logger = logging.getLogger(__name__)

_connections: dict[uuid.UUID, list[WebSocket]] = defaultdict(list)


async def register_connection(residence_id: uuid.UUID, ws: WebSocket) -> None:
    await ws.accept()
    _connections[residence_id].append(ws)


def unregister_connection(residence_id: uuid.UUID, ws: WebSocket) -> None:
    if ws in _connections[residence_id]:
        _connections[residence_id].remove(ws)


async def _broadcast(residence_id: uuid.UUID, payload: dict) -> None:
    dead: list[WebSocket] = []
    for ws in list(_connections[residence_id]):
        try:
            await ws.send_json(payload)
        except Exception:
            # Connection dropped without a clean WebSocketDisconnect (e.g.
            # network blip) -- drop it so we stop trying to write to it.
            dead.append(ws)
    for ws in dead:
        unregister_connection(residence_id, ws)


def notify_reception_checkin_complete(residence_id: uuid.UUID, checkin: CheckIn) -> None:
    """Called from sync service code, so we can't `await` the send
    directly -- schedule the actual broadcast on the running event loop
    instead. FastAPI/uvicorn always has a running loop by the time a
    request is being handled, so this is safe from request-handling code
    paths (including background jobs that run inside the app's loop)."""
    payload = {
        "type": "checkin_completed",
        "checkin_id": str(checkin.id),
        "room_id": str(checkin.room_id),
    }
    try:
        loop = asyncio.get_running_loop()
    except RuntimeError:
        # No running loop (e.g. called from a plain script/test) -- nothing
        # to broadcast to, so just log and move on rather than raising.
        logger.warning("notify_reception_checkin_complete called with no running event loop")
        return
    loop.create_task(_broadcast(residence_id, payload))
