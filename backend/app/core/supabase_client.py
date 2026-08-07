"""Single shared Supabase client using the service role key — this is a
backend-only, trusted context (never expose the service role key to the
frontend). Used for Storage and Auth Admin operations (inviting staff).

The frontend uses its own client with the anon key; see frontend/lib/supabase.ts."""

from functools import lru_cache

from supabase import Client, create_client

from app.core.config import settings


class SupabaseConfigError(RuntimeError):
    """Env vars Supabase manquantes/inexploitables — action requise sur Railway."""


@lru_cache
def get_supabase_admin() -> Client:
    """Crée (et met en cache) le client Supabase service-role.

    Lève ``SupabaseConfigError`` avec un message ACTIONNABLE si la
    configuration est inexploitable — au lieu de laisser ``create_client``
    lever une ``SupabaseException`` brute (message anglais, impossible à
    relier à une variable Railway). Symptôme prod : le dashboard (lectures
    DB) fonctionne mais « Inviter », « Créer une résidence » et « Reset mot
    de passe » échouent en 500.
    """
    if not settings.SUPABASE_URL:
        raise SupabaseConfigError(
            "SUPABASE_URL manquante sur Railway. Copiez-la depuis backend/.env "
            "(Project Settings → API → Project URL)."
        )
    if not settings.SUPABASE_SERVICE_ROLE_KEY:
        raise SupabaseConfigError(
            "SUPABASE_SERVICE_ROLE_KEY manquante sur Railway. Copiez la clé "
            "service_role depuis backend/.env (Project Settings → API → "
            "service_role — JAMAIS la clé anon)."
        )
    try:
        return create_client(settings.SUPABASE_URL, settings.SUPABASE_SERVICE_ROLE_KEY)
    except Exception as exc:  # noqa: BLE001 — on transforme en message clair
        raise SupabaseConfigError(
            f"Impossible d'initialiser le client Supabase service-role "
            f"({type(exc).__name__}: {exc}). Vérifiez SUPABASE_URL et "
            f"SUPABASE_SERVICE_ROLE_KEY sur Railway (project → Variables), "
            f"puis redéployez."
        ) from exc
