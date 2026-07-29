"""Tests pour le calcul du niveau de confiance et la structure du retour OCR.

Ces tests vérifient que ``_compute_confidence`` retourne la bonne valeur
pour chaque combinaison et que ``extract_identity_fields`` inclut bien
tous les champs attendus (notamment ``confidence`` et ``mrz_checksum_errors``).
"""

import pytest

from app.services.ocr_service import (
    _compute_confidence,
    extract_identity_fields,
)

# ===========================================================================
# _compute_confidence — unitaire
# ===========================================================================


class TestComputeConfidence:
    def test_high_when_mrz_valid(self):
        """MRZ trouvé + tous les checksums passent → high."""
        assert _compute_confidence(mrz_found=True, mrz_valid=True, mrz_source=True) == "high"

    def test_medium_when_mrz_invalid(self):
        """MRZ trouvé mais checksum invalide → medium."""
        assert _compute_confidence(mrz_found=True, mrz_valid=False, mrz_source=True) == "medium"

    def test_low_when_no_mrz(self):
        """Pas de MRZ → low."""
        assert _compute_confidence(mrz_found=False, mrz_valid=None, mrz_source=False) == "low"

    def test_low_when_mrz_found_but_no_source(self):
        """Cas limite : MRZ trouvé mais pas utilisé comme source → low."""
        assert _compute_confidence(mrz_found=True, mrz_valid=None, mrz_source=False) == "low"

    def test_medium_regression(self):
        """Vérifie que mrz_valid=False produit bien medium, pas high ou low."""
        assert _compute_confidence(True, None, True) == "low"   # valid=None → low
        assert _compute_confidence(True, True, True) == "high"  # valid=True → high
        assert _compute_confidence(True, False, True) == "medium"  # valid=False → medium


# ===========================================================================
# extract_identity_fields — structure du retour
# ===========================================================================

# Liste exhaustive des clés que l'OCR doit retourner
REQUIRED_KEYS = [
    "first_name", "last_name", "date_of_birth",
    "nationality", "gender", "document_number", "expiration_date",
    "raw_text", "glare_detected",
    "mrz_source", "mrz_found", "mrz_valid", "mrz_checksum_errors",
    "confidence",
]


class TestOcrResultStructure:
    """Vérifie que ``extract_identity_fields`` retourne toujours la même
    structure de clés, quelle que soit la méthode d'extraction employée
    (MRZ ou heuristique)."""

    def test_all_keys_present_heuristic(self, cnie_recto_bytes):
        """Le retour heuristique (recto CNIE) inclut toutes les clés."""
        result = extract_identity_fields(cnie_recto_bytes, "national_id")
        for key in REQUIRED_KEYS:
            assert key in result, f"Clé manquante (recto, heuristic) : {key!r}"

    def test_all_keys_present_mrz(self, cnie_verso_bytes):
        """Le retour MRZ (verso CNIE) inclut toutes les clés."""
        result = extract_identity_fields(cnie_verso_bytes, "national_id")
        for key in REQUIRED_KEYS:
            assert key in result, f"Clé manquante (verso, MRZ) : {key!r}"

    @pytest.mark.parametrize("image_fixture,doc_type,expected_confidence", [
        ("cnie_recto_bytes", "national_id", "low"),
        ("cnie_verso_bytes", "national_id", "medium"),
    ])
    def test_confidence_levels(self, image_fixture, doc_type, expected_confidence, request):
        """Vérifie le niveau de confiance pour chaque type d'image."""
        image_bytes = request.getfixturevalue(image_fixture)
        result = extract_identity_fields(image_bytes, doc_type)
        assert result.get("confidence") == expected_confidence, (
            f"{image_fixture} : expected {expected_confidence}, got {result.get('confidence')}"
        )

    def test_confidence_type(self, cnie_recto_bytes):
        """confidence est toujours une string parmi high/medium/low."""
        result = extract_identity_fields(cnie_recto_bytes, "national_id")
        assert result["confidence"] in ("high", "medium", "low")

    def test_mrz_checksum_errors_type(self, cnie_verso_bytes):
        """mrz_checksum_errors est toujours une list."""
        result = extract_identity_fields(cnie_verso_bytes, "national_id")
        assert isinstance(result["mrz_checksum_errors"], list)

    def test_empty_result_on_corrupt_bytes(self):
        """Des bytes invalides → pas d'erreur, juste des champs vides + low."""
        result = extract_identity_fields(b"\x00\xff\x00\xff", "passport")
        assert result["confidence"] == "low"
        assert result["mrz_source"] is False
        assert result["mrz_found"] is False
        assert all(result[k] is None for k in [
            "first_name", "last_name", "date_of_birth", "nationality",
            "gender", "document_number", "expiration_date",
        ])
