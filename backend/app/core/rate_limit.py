"""Rate limiting for public, unauthenticated guest endpoints.

Authenticated dashboard endpoints are already protected by requiring a
valid Supabase JWT, so they're not in scope here. The guest-facing
`/checkins/public/...` routes have no auth at all by design (a guest
hasn't logged in), which makes them the obvious abuse target — this
limiter is what closes that gap.

Keyed by client IP. If this API ever runs behind a proxy/load balancer,
make sure `X-Forwarded-For` is trusted correctly (see deployment notes) or
every request will appear to come from the proxy's IP and share one bucket.
"""

from slowapi import Limiter
from slowapi.util import get_remote_address

limiter = Limiter(key_func=get_remote_address)
