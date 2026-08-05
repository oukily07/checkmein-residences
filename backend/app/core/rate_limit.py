"""Rate limiting for public, unauthenticated guest endpoints.

Authenticated dashboard endpoints are already protected by requiring a
valid Supabase JWT, so they're not in scope here. The guest-facing
`/checkins/public/...` routes have no auth at all by design (a guest
hasn't logged in), which makes them the obvious abuse target — this
limiter is what closes that gap.

Keyed by the REAL client IP. Behind Railway's edge proxy `request.client.host`
is the proxy's IP for every request → all guests would share ONE global bucket
(one abusive guest 429s everyone, per-IP protection dead). Railway overwrites
`X-Forwarded-For` at every hop, so its FIRST element is the true client IP and
can't be forged by the client. We only trust it when explicitly configured
(`TRUST_PROXY_FOR_RATE_LIMIT=true`, set on Railway) — in local dev we keep the
TCP peer so a direct caller can't spoof its own bucket.
"""

from slowapi import Limiter

from app.core.config import settings


def _client_ip(request) -> str:
    if settings.TRUST_PROXY_FOR_RATE_LIMIT:
        xff = request.headers.get("X-Forwarded-For")
        if xff:
            return xff.split(",")[0].strip() or "unknown"
    return request.client.host


limiter = Limiter(key_func=_client_ip)
