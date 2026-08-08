"""Tests pour le calcul du niveau de confiance et la structure du retour OCR.

Ces tests vérifient que ``_compute_confidence`` retourne la bonne valeur
pour chaque combinaison et que ``extract_identity_fields`` inclut bien
tous les champs attendus (notamment ``confidence`` et ``mrz_checksum_errors``).
"""

import pytest

from app.services import ocr_service
from app.services.ocr_service import (
    _classify_ocr_error,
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
    # État explicite de l'OCR (échec du moteur ≠ champ vide) — ajouté pour que
    # le client puisse afficher « pourquoi » au lieu d'un retour vide muet.
    "ocr_ok", "ocr_error_code", "ocr_error",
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
        """Des bytes invalides → on ne les confond PAS avec un « document lu
        sans rien » : l'engin OCR ne peut pas les traiter, donc ```ocr_ok=False```
        (le client affichera une erreur explicite). Les champs restent None,
        le statut n'est PAS publié (aucune 500)."""
        result = extract_identity_fields(b"\x00\xff\x00\xff", "passport")
        assert result["confidence"] == "low"
        assert result["mrz_source"] is False
        assert result["mrz_found"] is False
        assert result["ocr_ok"] is False          # l'analyse a réellement échoué
        assert result["ocr_error_code"] in (      # cause catégorisée
            "model_unavailable", "model_download_failed", "model_load_failed", "inference_failed",
        )
        assert all(result[k] is None for k in [
            "first_name", "last_name", "date_of_birth", "nationality",
            "gender", "document_number", "expiration_date",
        ])


# ===========================================================================
# Échec EXPLICITE de l'OCR — le client doit savoir POURQUOI
# ===========================================================================


class TestClassifyOcrError:
    """Classification d'une exception OCR en (code, message) stable."""

    def test_import_error(self):
        code, msg = _classify_ocr_error(ImportError("no module named 'doctr'"))
        assert code == "model_unavailable"
        assert msg

    def test_doctr_not_installed_runtime_error(self):
        code, _ = _classify_ocr_error(RuntimeError("python-doctr is not installed"))
        assert code == "model_unavailable"

    def test_model_load_failed(self):
        code, _ = _classify_ocr_error(RuntimeError("CUDA out of memory"))
        assert code == "model_load_failed"

    def test_download_failed_timeout(self):
        code, _ = _classify_ocr_error(TimeoutError("weight download timed out"))
        assert code == "model_download_failed"

    def test_unknown_inference_error(self):
        code, _ = _classify_ocr_error(ValueError("boom"))
        assert code == "inference_failed"


class TestOcrExplicitErrorOnFailure:
    """Quand le moteur OCR échoue, le retour le signale (pas un vide muet)."""

    def test_runtime_failure_sets_ocr_ok_false(self, monkeypatch):
        """```_run_doctr`` lève (ex. torch absent sur Railway) → le retour
        expose ```ocr_ok=False``` + un code de cause, pour que le client
        affiche un message clair au lieu du « analyse puis rien » d'avant."""
        def _boom(_image_bytes):
            raise ImportError("no module named 'torch'")

        monkeypatch.setattr(ocr_service, "_run_doctr", _boom)
        result = extract_identity_fields(b"\xff\xd8\xff\xe0 FAKEJPEG", "national_id")
        assert result["ocr_ok"] is False
        assert result["ocr_error_code"] == "model_unavailable"
        assert result["ocr_error"]
        assert result["confidence"] == "low"

    def test_success_sets_ocr_ok_true(self, cnie_recto_bytes):
        """Sur un scan réussi, ```ocr_ok=True``` et aucune erreur."""
        result = extract_identity_fields(cnie_recto_bytes, "national_id")
        assert result["ocr_ok"] is True
        assert result["ocr_error_code"] is None
        assert result["ocr_error"] is None
