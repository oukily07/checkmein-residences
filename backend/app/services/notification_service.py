"""Push updates to the reception dashboard.

Two transports, selected by ``settings.REDIS_URL``:

- **In-process pub/sub** (default, single API process): a dict keyed by
  ``residence_id`` holds the connected WebSockets and we broadcast directly
  to them.
- **Redis pub/sub** (multi-worker): every worker subscribes to the
  ``checkin:*`` channels and publishes there. A message published by any
  worker is delivered to *every* worker's listener, which in turn broadcasts
  to its own local sockets — so a check-in completed on worker A reaches the
  dashboard socket attached to worker B. If the publish fails (Redis down),
  we fall back to the local broadcast so a notification is never lost
  needlessly.

The Redis client is imported lazily so that environments without the
``redis`` package installed (e.g. test runs) degrade to the in-process mode
instead of crashing at import time.
"""

import asyncio
import json
import logging
import uuid
from collections import defaultdict

from fastapi import WebSocket

from app.core.config import settings
from app.models.checkin import CheckIn

logger = logging.getLogger(__name__)

_connections: dict[uuid.UUID, list[WebSocket]] = defaultdict(list)

CHANNEL_PREFIX = "checkin:"

_redis_client = None
_listener_task: asyncio.Task | None = None


def _redis_enabled() -> bool:
    return bool(settings.REDIS_URL)


def _get_redis_client():
    """Shared async Redis client used for publishing (lazy, cached)."""
    global _redis_client
    if _redis_client is None:
        import redis.asyncio as aioredis  # noqa: PLC0415

        _redis_client = aioredis.from_url(
            settings.REDIS_URL,
            socket_connect_timeout=2,
            socket_timeout=2,
            decode_responses=True,
        )
    return _redis_client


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


def _build_payload(checkin: CheckIn, guest_name: str | None = None, room_number: str | None = None) -> dict:
    return {
        "type": "checkin_completed",
        "checkin_id": str(checkin.id),
        "room_id": str(checkin.room_id),
        "room_number": room_number,
        "guest_name": guest_name,
    }


async def _redis_publish(residence_id: uuid.UUID, payload: dict) -> bool:
    """Publish to Redis. Returns True on success, False on any failure."""
    try:
        client = _get_redis_client()
        await client.publish(f"{CHANNEL_PREFIX}{residence_id}", json.dumps(payload, default=str))
        return True
    except Exception as e:
        logger.warning("Redis publish failed (falling back to local broadcast): %s", e)
        return False


async def _redis_listener_loop() -> None:
    """Subscribe to all ``checkin:*`` channels and broadcast to local sockets.

    Each API worker runs its own listener; a message published by any worker
    is re-broadcast by every worker to *its* local WebSocket connections.
    """
    import redis.asyncio as aioredis  # noqa: PLC0415

    listener = aioredis.from_url(
        settings.REDIS_URL,
        socket_connect_timeout=2,
        socket_timeout=60,  # long enough to survive idle pub/sub gaps
        decode_responses=True,
    )
    pubsub = listener.pubsub()
    await pubsub.psubscribe(f"{CHANNEL_PREFIX}*")
    logger.info("Redis pub/sub listener started on '%s*'", CHANNEL_PREFIX)
    try:
        async for message in pubsub.listen():
            if message.get("type") != "pmessage":
                continue
            channel = message.get("channel") or ""
            if not channel.startswith(CHANNEL_PREFIX):
                continue
            residence_raw = channel[len(CHANNEL_PREFIX):]
            try:
                residence_id = uuid.UUID(residence_raw)
            except (ValueError, TypeError):
                continue
            data = message.get("data")
            if not data:
                continue
            try:
                payload = json.loads(data)
            except (json.JSONDecodeError, TypeError):
                continue
            await _broadcast(residence_id, payload)
    except asyncio.CancelledError:
        logger.info("Redis pub/sub listener stopped")
        raise
    except Exception as e:
        logger.error("Redis pub/sub listener error: %s", e)
    finally:
        try:
            await pubsub.unsubscribe()
            await pubsub.aclose()
            await listener.aclose()
        except Exception:
            pass


async def start_redis_listener() -> None:
    """Start the Redis listener background task (no-op when Redis disabled)."""
    global _listener_task
    if not _redis_enabled():
        return
    if _listener_task is not None and not _listener_task.done():
        return
    _listener_task = asyncio.create_task(_redis_listener_loop())


async def stop_redis_listener() -> None:
    global _listener_task
    if _listener_task is None:
        return
    _listener_task.cancel()
    try:
        await _listener_task
    except asyncio.CancelledError:
        pass
    _listener_task = None


def notify_reception_checkin_complete(
    residence_id: uuid.UUID,
    checkin: CheckIn,
    guest_name: str | None = None,
    room_number: str | None = None,
) -> None:
    """Called from sync service code, so we can't `await` the send
    directly -- schedule the actual broadcast on the running event loop
    instead. FastAPI/uvicorn always has a running loop by the time a
    request is being handled, so this is safe from request-handling code
    paths (including background jobs that run inside the app's loop)."""
    payload = _build_payload(checkin, guest_name, room_number)
    try:
        loop = asyncio.get_running_loop()
    except RuntimeError:
        # No running loop (e.g. called from a plain script/test) -- nothing
        # to broadcast to, so just log and move on rather than raising.
        logger.warning("notify_reception_checkin_complete called with no running event loop")
        return

    if _redis_enabled():
        async def _publish_and_broadcast() -> None:
            published = await _redis_publish(residence_id, payload)
            # Redis down → ne pas perdre la notification si des clients sont
            # attachés à CE process (mono-process de secours).
            if not published:
                await _broadcast(residence_id, payload)

        loop.create_task(_publish_and_broadcast())
    else:
        loop.create_task(_broadcast(residence_id, payload))
