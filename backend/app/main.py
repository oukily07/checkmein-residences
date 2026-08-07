import asyncio
import logging

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.middleware.gzip import GZipMiddleware
from fastapi.responses import Response
from slowapi import _rate_limit_exceeded_handler
from slowapi.errors import RateLimitExceeded
from slowapi.middleware import SlowAPIMiddleware
from starlette.types import ASGIApp, Receive, Scope, Send

from app.api.v1.router import api_router
from app.core.config import settings
from app.core.rate_limit import limiter
from app.core.supabase_client import get_supabase_admin
from app.services.notification_service import start_redis_listener, stop_redis_listener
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

# GZip — ajouté EN DERNIER → middleware le plus externe : il compresse le
# corps de toutes les réponses HTTP ≥ 500 octets (liste/détail réservation,
# OCR, etc.). Le JSON était jusque-là transféré en clair ; sur le dashboard
# hôte (liste ~5-10 Ko) et les pages guest (infos appartement), ça réduit
# la charge réseau de ~70 % sans aucun coût CPU significatif à cette
# échelle. Les WebSockets ne passent pas par ici (scope != http).
app.add_middleware(GZipMiddleware, minimum_size=500)

app.include_router(api_router, prefix=settings.API_V1_PREFIX)


def _warn_if_frontend_url_bad() -> None:
    """Alerte dès le démarrage si FRONTEND_URL est un domaine de dev/interne.

    Un FRONTEND_URL oublié sur Railway (défaut localhost) ou pointé vers un
    domaine d'hébergement d'essai (*.vercel.app, *.railway.app) produit des
    emails de réservation au lien incohérent avec le domaine d'expéditeur →
    classés spam par Gmail. On prévient fort, sans bloquer le démarrage.
    """
    bad_markers = ("localhost", "127.0.0.1", "0.0.0.0",
                   ".vercel.app", ".railway.app", ".onrender.com")
    if any(m in settings.FRONTEND_URL.lower() for m in bad_markers):
        logging.warning(
            "FRONTEND_URL pointe vers un domaine de dev (%s) : "
            "les liens de réservation dans les emails seront classés spam. "
            "Définissez FRONTEND_URL=https://www.votre-domaine.com sur Railway.",
            settings.FRONTEND_URL,
        )


def _warn_if_whatsapp_not_configured() -> None:
    """Alerte fort au démarrage si le canal PRINCIPAL (WhatsApp/Infobip)
    n'est pas entièrement configuré.

    Sans lui, les liens de réservation partent en repli email (Resend) —
    fonctionnel, mais pas le canal que le client a choisi. On prévient sans
    bloquer le démarrage.
    """
    missing = [
        name for name, value in (
            ("INFOBIP_BASE_URL", settings.INFOBIP_BASE_URL),
            ("INFOBIP_API_KEY", settings.INFOBIP_API_KEY),
            ("INFOBIP_SENDER_ID", settings.INFOBIP_SENDER_ID),
            ("INFOBIP_BOOKING_TEMPLATE_NAME", settings.INFOBIP_BOOKING_TEMPLATE_NAME),
        )
        if not value
    ]
    if missing:
        logging.error(
            "Canal principal WhatsApp/Infobip incomplet — variables manquantes : %s. "
            "Les liens de réservation partiront en repli email (Resend). Définissez-les "
            "sur Railway : INFOBIP_BASE_URL, INFOBIP_API_KEY, INFOBIP_SENDER_ID, "
            "INFOBIP_BOOKING_TEMPLATE_NAME.",
            ", ".join(missing),
        )


def _warn_if_resend_not_configured() -> None:
    """Alerte au démarrage si le service email Resend ne peut pas partir.

    Sans RESEND_API_KEY, ou avec un RESEND_FROM_EMAIL sur un domaine non
    vérifié, les emails d'invitation admin, de reset de mot de passe et de
    réservation (repli) ne partent JAMAIS — alors que le frontend affiche
    « envoyé ». Alerte forte, non bloquante.
    """
    if not settings.RESEND_API_KEY:
        logging.error(
            "RESEND_API_KEY manquante : aucun email (invitation admin, reset "
            "mot de passe, repli réservation) ne partira. Ajoutez "
            "RESEND_API_KEY=<re_...> dans Railway → Variables."
        )
        return
    _from_domain = settings.RESEND_FROM_EMAIL.rsplit("@", 1)[-1].lower()
    if _from_domain in ("salamanca-habitat.com", "votre-domaine.com", "resend.dev"):
        logging.error(
            "RESEND_FROM_EMAIL pointe vers un domaine non vérifié (%s) : "
            "Resend rejette TOUS les emails. Définissez "
            "RESEND_FROM_EMAIL=no-reply@yourhouseishere.com (domaine VÉRIFIÉ "
            "dans le dashboard Resend) sur Railway.",
            settings.RESEND_FROM_EMAIL,
        )


def _warn_if_supabase_admin_broken() -> None:
    """Vérifie au démarrage que la clé service-role Supabase permet les
    opérations Admin (``invite_user_by_email`` etc.).

    Symptôme classique en prod : le dashboard fonctionne (lectures DB) mais
    INVITER un admin / CRÉER une résidence / réinitialiser un mot de passe
    échoue en 500 — la clé ``SUPABASE_SERVICE_ROLE_KEY`` sur Railway est
    alors absente, expirée ou antérieure à une rotation. ``create_client`` ne
    valide rien à la construction : c'est au premier appel Admin (ici
    ``list_users``, lecture seule) qu'on voit la 401. Alerte forte, non
    bloquante, exécutée en arrière-plan pour ne pas retarder /health."""
    try:
        users = get_supabase_admin().auth.admin.list_users(page=1, per_page=1)
        if isinstance(users, list):
            logging.info("Supabase Admin API OK (%d user(s) visible)", len(users))
    except Exception as exc:  # noqa: BLE001 — alerte de diagnostic, on ne bloque pas
        logging.error(
            "SUPABASE_SERVICE_ROLE_KEY inutilisable (%s: %s). Conséquences : "
            "« Inviter un admin », « Créer une résidence » et « Reset mot de passe » "
            "échoueront en 500 sur le dashboard super admin, alors que le reste "
            "fonctionne (lectures DB). Vérifiez la variable sur Railway (project → "
            "Variables → SUPABASE_SERVICE_ROLE_KEY) et qu'elle n'a pas expiré "
            "(rotation des clés du projet Supabase).",
            type(exc).__name__,
            str(exc)[:200],
        )


@app.on_event("startup")
async def startup_services():
    """Démarre les services de fond.

    Le modèle OCR n'est PAS pré-chargé par défaut (``OCR_PREWARM=false``) : sur
    le conteneur Railway 2 Go, le warm-up en tâche de fond faisait planter le
    process au démarrage — crash SANS traceback (OOM ou segfault natif pendant
    le chargement des poids, juste précédé du flood de warnings NNPACK à
    l'import de torch). L'OCR se charge donc en lazy-load à la première
    requête d'upload : l'app démarre léger et reste debout ; le premier scan
    paie le cold start (téléchargement + chargement, ~10-30 s). Réactiver le
    warm-up via ``OCR_PREWARM=true`` uniquement sur une instance assez en RAM.

    Le reste : alertes de configuration au démarrage, vérification Supabase
    Admin (lecture seule, en arrière-plan), et le listener Redis pub/sub pour
    les notifications en temps réel (no-op si REDIS_URL n'est pas configuré)."""
    _warn_if_frontend_url_bad()
    _warn_if_whatsapp_not_configured()
    _warn_if_resend_not_configured()
    asyncio.create_task(asyncio.to_thread(_warn_if_supabase_admin_broken))
    if settings.OCR_PREWARM:
        asyncio.create_task(asyncio.to_thread(warm_model))
    await start_redis_listener()


@app.on_event("shutdown")
async def shutdown_services():
    await stop_redis_listener()


@app.get("/health")
def health():
    return {"status": "ok"}
