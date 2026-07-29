from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import Response
from slowapi import _rate_limit_exceeded_handler
from slowapi.errors import RateLimitExceeded
from slowapi.middleware import SlowAPIMiddleware
from starlette.types import ASGIApp, Receive, Scope, Send

from app.api.v1.router import api_router
from app.core.config import settings
from app.core.rate_limit import limiter
from app.services.ocr_service import warm_model

app = FastAPI(title=settings.PROJECT_NAME)

app.state.limiter = limiter
app.add_exception_handler(RateLimitExceeded, _rate_limit_exceeded_handler)
app.add_middleware(SlowAPIMiddleware)

app.add_middleware(
    CORSMiddleware,
    allow_origins=[settings.FRONTEND_URL],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


# ── Security headers middleware ─────────────────────────────────────────────
class SecurityHeadersMiddleware:
    """Add hardening response headers to every HTTP response.

    CSP is deliberately permissive — the frontend (Next.js) manages its own
    strict CSP via ``next.config.js`` metadata.  Here we only add headers
    that can't be set from Next.js alone (e.g. ``X-Frame-Options`` on API
    responses that might be loaded by a residence's own tools).
    """

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        async def _send(message):
            if message["type"] == "http.response.start":
                headers = message.get("headers", [])
                headers.extend(
                    [
                        (b"x-content-type-options", b"nosniff"),
                        (b"x-frame-options", b"DENY"),
                        (b"x-xss-protection", b"0"),  # Deprecated — '0' disables the legacy filter cleanly
                        (b"referrer-policy", b"strict-origin-when-cross-origin"),
                    ]
                )
                message["headers"] = headers
            await send(message)

        await self.app(scope, receive, _send)


app.add_middleware(SecurityHeadersMiddleware)
# ── End security headers ────────────────────────────────────────────────────

app.include_router(api_router, prefix=settings.API_V1_PREFIX)


@app.on_event("startup")
def warm_ocr_at_startup():
    """Pre-load the DocTR model so the first guest doesn't wait 10-30 s
    for the weights to download and load.  Safe to call even if python-doctr
    isn't installed — logs a warning and moves on."""
    warm_model()


# --- Automatic guest reminders (dinner/checkout/gym) ---
from apscheduler.schedulers.asyncio import AsyncIOScheduler
from app.services.reminder_service import run_reminder_sweep


@app.on_event("startup")
def start_reminder_scheduler():
    """Fire `run_reminder_sweep` every 15 minutes in the background.

    The sweep is idempotent (guarded by ReminderLog) so overlapping runs
    are safe.  Hotels without meal times, checkout times, or gym hours
    simply get no reminders for those categories.
    """
    scheduler = AsyncIOScheduler()
    scheduler.add_job(run_reminder_sweep, "interval", minutes=15)
    scheduler.start()


@app.get("/health")
def health():
    return {"status": "ok"}
