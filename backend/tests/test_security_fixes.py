"""Tests des correctifs de sécurité (audit cybersécurité).

Couvert ici :
  - Fix A : StaffInviteRequest refuse le rôle super_admin (escalade de
    privilège) — un admin ne peut pas s'inviter en super_admin.
  - Fix B : _require_link_token — les endpoints publics de mutation exigent
    le link_token (le secret du lien), pas seulement l'UUID checkin_id.
  - Fix C : validate_image_bytes — magic bytes (rejet SVG/HTML), dimensions
    anti-decompression-bomb, sans aucune dépendance de décodage pixel.
  - Fix E : decode_supabase_token fail-closed — pas de fallback HS256 quand
    le JWKS est indisponible (refus de tout token, jamais d'authentification
    forgée).

Les tests utilisent les vars d'env définies dans tests/conftest.py.
"""

import struct
from types import SimpleNamespace

import pytest
from fastapi import HTTPException
from jose import JWTError
from pydantic import ValidationError

from app.models.staff_profile import StaffRole
from app.schemas.auth import StaffInviteRequest


# ---------------------------------------------------------------------------
# Fix A — invitation plafonnée (pas de super_admin par un admin de résidence)
# ---------------------------------------------------------------------------


class TestStaffInviteRoleCap:
    def test_super_admin_role_is_rejected(self):
        """Un admin ne doit pas pouvoir créer un compte super_admin."""
        with pytest.raises(ValidationError):
            StaffInviteRequest(email="admin@example.com", full_name="Admin", role=StaffRole.SUPER_ADMIN)

    def test_admin_role_allowed(self):
        req = StaffInviteRequest(email="admin@example.com", full_name="Admin", role=StaffRole.ADMIN)
        assert req.role == StaffRole.ADMIN

    def test_staff_is_default_role(self):
        req = StaffInviteRequest(email="staff@example.com", full_name="Staff")
        assert req.role == StaffRole.STAFF

    def test_super_admin_value_string_rejected(self):
        """Même en passant la valeur brute 'super_admin' → refusé."""
        with pytest.raises(ValidationError):
            StaffInviteRequest(email="x@example.com", full_name="X", role="super_admin")


# ---------------------------------------------------------------------------
# Fix B — portail link_token sur les endpoints publics de mutation
# ---------------------------------------------------------------------------


class TestLinkTokenGate:
    def _make(self, token):
        return SimpleNamespace(link_token=token)

    def test_missing_token_raises_404(self):
        from app.api.v1.endpoints.checkins import _require_link_token

        with pytest.raises(HTTPException) as exc:
            _require_link_token(self._make("secret"), None)
        assert exc.value.status_code == 404

    def test_wrong_token_raises_404(self):
        from app.api.v1.endpoints.checkins import _require_link_token

        with pytest.raises(HTTPException) as exc:
            _require_link_token(self._make("secret-token"), "wrong-token")
        assert exc.value.status_code == 404

    def test_cancelled_booking_has_no_token(self):
        """Réservation annulée → link_token None → refus même avec un token."""
        from app.api.v1.endpoints.checkins import _require_link_token

        with pytest.raises(HTTPException):
            _require_link_token(self._make(None), "secret-token")

    def test_matching_token_passes(self):
        from app.api.v1.endpoints.checkins import _require_link_token

        _require_link_token(self._make("secret-token"), "secret-token")  # ne doit pas lever


# ---------------------------------------------------------------------------
# Fix C — validation d'image (magic bytes + dimensions)
# ---------------------------------------------------------------------------


class TestImageValidation:
    def test_rejects_svg(self):
        """SVG = XML avec <script> possible — jamais accepté comme image."""
        from app.services.ocr_utils import validate_image_bytes

        svg = b'<svg xmlns="http://www.w3.org/2000/svg"><script>alert(1)</script></svg>'
        with pytest.raises(ValueError):
            validate_image_bytes(svg)

    def test_rejects_html_and_garbage(self):
        from app.services.ocr_utils import validate_image_bytes

        for bad in (b"<html><body>x</body></html>", b"not an image at all"):
            with pytest.raises(ValueError):
                validate_image_bytes(bad)

    def test_accepts_png(self):
        from app.services.ocr_utils import validate_image_bytes

        png = b"\x89PNG\r\n\x1a\n" + b"\x00\x00\x00\x0dIHDR" + struct.pack(">II", 800, 600) + b"\x08\x06\x00\x00\x00"
        assert validate_image_bytes(png) == "png"

    def test_accepts_jpeg(self):
        from app.services.ocr_utils import validate_image_bytes

        jpeg = (
            b"\xff\xd8\xff\xe0\x00\x10JFIF\x00\x01"          # SOI + APP0
            + b"\xff\xc0\x00\x11\x08"                        # SOF0 + longueur + précision
            + struct.pack(">HH", 50, 60)                     # hauteur 50, largeur 60
        )
        assert validate_image_bytes(jpeg) == "jpeg"

    def test_rejects_pixel_bomb(self):
        """Dimensions déclarées 40000×40000 = 1,6 Gpx → refus (bombe)."""
        from app.services.ocr_utils import validate_image_bytes

        bomb = b"\x89PNG\r\n\x1a\n" + b"\x00\x00\x00\x0dIHDR" + struct.pack(">II", 40000, 40000) + b"\x08\x06\x00\x00\x00"
        with pytest.raises(ValueError):
            validate_image_bytes(bomb)

    def test_rejects_oversized_side(self):
        from app.services.ocr_utils import validate_image_bytes

        wide = b"\x89PNG\r\n\x1a\n" + b"\x00\x00\x00\x0dIHDR" + struct.pack(">II", 30000, 100) + b"\x08\x06\x00\x00\x00"
        with pytest.raises(ValueError):
            validate_image_bytes(wide)

    def test_accepts_webp(self):
        from app.services.ocr_utils import validate_image_bytes

        # VP8X : width-1=411 (0x19B), height-1=347 (0x15B), 24 bits big-endian
        webp = (
            b"RIFF" + struct.pack("<I", 20) + b"WEBP" + b"VP8X"
            + b"\x0f" + b"\x00\x00\x00"
            + (411).to_bytes(3, "big") + (347).to_bytes(3, "big")
        )
        assert validate_image_bytes(webp) == "webp"


# ---------------------------------------------------------------------------
# Fix E — JWT fail-closed (pas de fallback HS256)
# ---------------------------------------------------------------------------


class TestJwtFailClosed:
    def test_token_rejected_when_jwks_empty(self):
        """JWKS indisponible (cas dev/CI) → aucun token accepté, pas de
        fallback HS256 : un token signé au secret statique est refusé."""
        from app.core import security

        # Token forgé signé HS256 avec le secret « test » — doit être REFUSÉ
        import base64
        import json

        def _b64(obj):
            raw = json.dumps(obj).encode()
            return base64.urlsafe_b64encode(raw).rstrip(b"=").decode()

        header = _b64({"alg": "HS256", "kid": "forged"})
        payload = _b64({"sub": "00000000-0000-0000-0000-000000000000", "aud": "authenticated"})
        # signature factice — peu importe, la résolution JWK échoue d'abord
        token = f"{header}.{payload}.AAAA"

        with pytest.raises(JWTError):
            security.decode_supabase_token(token)

    def test_empty_token_rejected(self):
        from app.core import security

        with pytest.raises(JWTError):
            security.decode_supabase_token("")
