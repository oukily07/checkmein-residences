"""Single shared Supabase client using the service role key — this is a
backend-only, trusted context (never expose the service role key to the
frontend). Used for Storage and Auth Admin operations (inviting staff).

The frontend uses its own client with the anon key; see frontend/lib/supabase.ts."""

from functools import lru_cache

from supabase import Client, create_client

from app.core.config import settings


@lru_cache
def get_supabase_admin() -> Client:
    return create_client(settings.SUPABASE_URL, settings.SUPABASE_SERVICE_ROLE_KEY)
