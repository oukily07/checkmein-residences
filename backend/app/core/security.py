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
    with urlopen(url) as resp:
        body = json.loads(resp.read().decode())
    return body.get("keys", [])


# Cache the JWKS at module load time — the keys rotate infrequently (if ever
# for a Supabase project). If you see a sudden burst of auth failures, add a
# TTL-based refresh or call _fetch_jwks on a timer.
try:
    _JWKS: list[dict[str, Any]] = _fetch_jwks()
except OSError:
    # Network unavailable (local dev without network, CI, etc.) — fall back to
    # HS256 verification using the static secret.
    _JWKS = []
    print("[security] JWKS fetch failed — falling back to HS256 verification")


def _get_jwk_for_token(token: str) -> dict[str, Any] | None:
    """Extract the ``kid`` from the JWT header and return the matching JWK."""
    # Parse the unprotected header (URL-safe base64)
    header_b64 = token.split(".")[0]
    padding = 4 - len(header_b64) % 4
    if padding and padding != 4:
        header_b64 += "=" * padding
    from base64 import urlsafe_b64decode  # noqa: PLC0415

    header = json.loads(urlsafe_b64decode(header_b64))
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
    for logged-in users."""
    jwk_data = _get_jwk_for_token(token)
    if jwk_data is None:
        if not _JWKS:
            # JWKS never loaded — try HS256 verification as a fallback
            return jwt.decode(
                token,
                settings.SUPABASE_JWT_SECRET,
                algorithms=["HS256"],
                audience="authenticated",
            )
        msg = "No matching JWK for this token"
        raise JWTError(msg)

    # Fall back to HS256 if no JWK found (older projects)
    key = jwk.construct(jwk_data)
    return jwt.decode(
        token,
        key,
        algorithms=["ES256"],
        audience="authenticated",
    )


__all__ = ["decode_supabase_token", "JWTError"]
