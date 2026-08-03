"""JWT handling for Supabase Auth tokens.

CheckMeIn Residences no longer issues its own tokens — the frontend authenticates
directly against Supabase Auth (supabase.auth.signInWithPassword) and sends
the resulting access token to the backend. This module only verifies that
token; it never creates one.

Modern Supabase projects sign tokens with ES256 (ECDSA P-256) and expose the
public keys via a JWKS endpoint. We fetch the JWKS once at import time and
verify locally to avoid a round trip to Supabase on every request.
"""

import json
from typing import Any
from urllib.request import urlopen

from jose import JWTError, jwk, jwt

from app.core.config import settings


def _fetch_jwks() -> list[dict[str, Any]]:
    """Fetch the JWKS from Supabase's well-known endpoint."""
    url = f"{settings.SUPABASE_URL}/auth/v1/.well-known/jwks.json"
    # Timeout court : un JWKS lent ne doit pas bloquer indéfiniment le premier
    # appel d'authentification (et bloquer un worker derrière).
    with urlopen(url, timeout=5) as resp:
        body = json.loads(resp.read().decode())
    return body.get("keys", [])


# Cache the JWKS at module load time — the keys rotate infrequently (if ever
# for a Supabase project). If you see a sudden burst of auth failures, add a
# TTL-based refresh or call _fetch_jwks on a timer.
try:
    _JWKS: list[dict[str, Any]] = _fetch_jwks()
except OSError:
    # Network unavailable (local dev without network, CI, etc.) — on garde une
    # liste vide, et on REFUSE alors tous les tokens (fail-closed) : mieux vaut
    # une 401 qu'une authentification forgée via un fallback HS256 dont le
    # secret statique peut fuiter. En local, les tests override get_current_user.
    _JWKS = []
    print("[security] JWKS fetch failed — refusing to authenticate tokens (fail-closed)")


def _get_jwk_for_token(token: str) -> dict[str, Any] | None:
    """Extract the ``kid`` from the JWT header and return the matching JWK."""
    # Parse the unprotected header (URL-safe base64). Un header malformé
    # (base64 invalide, JSON tronqué) doit retomber sur ``None`` → JWTError,
    # PAS lever json.JSONDecodeError/binascii.Error qui ferait un 500.
    try:
        header_b64 = token.split(".")[0]
        padding = 4 - len(header_b64) % 4
        if padding and padding != 4:
            header_b64 += "=" * padding
        from base64 import urlsafe_b64decode  # noqa: PLC0415

        # binascii.Error et json.JSONDecodeError sont tous deux des
        # sous-classes de ValueError — un seul ``except`` suffit.
        header = json.loads(urlsafe_b64decode(header_b64))
    except ValueError:
        return None
    kid = header.get("kid")
    if not kid:
        return None
    for key in _JWKS:
        if key.get("kid") == kid:
            return key
    return None


def decode_supabase_token(token: str) -> dict[str, Any]:
    """Raises jose.JWTError if the token is invalid, expired, or the
    audience doesn't match. Supabase issues tokens with aud="authenticated"
    for logged-in users.

    Fail-closed : aucun fallback HS256. Le fallback historique vérifiait le
    token avec ``SUPABASE_JWT_SECRET`` quand le JWKS n'était pas joignable —
    mais quiconque disposait de ce secret statique pouvait alors forger un
    token admin. Les clés ES256 de Supabase ne sont jamais partagées ; si le
    JWKS est indisponible, l'authentification échoue (401) plutôt que de
    s'ouvrir. """
    jwk_data = _get_jwk_for_token(token)
    if jwk_data is None:
        msg = "No matching JWK for this token"
        raise JWTError(msg)

    key = jwk.construct(jwk_data)
    return jwt.decode(
        token,
        key,
        algorithms=["ES256"],
        audience="authenticated",
    )


__all__ = ["decode_supabase_token", "JWTError"]
