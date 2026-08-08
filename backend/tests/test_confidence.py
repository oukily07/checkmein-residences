"""Tests pour le calcul du niveau de confiance et la structure du retour OCR.

Ces tests vérifient que ``_compute_confidence`` retourne la bonne valeur
pour chaque combinaison et que ``extract_identity_fields`` inclut bien
tous les champs attendus (notamment ``confidence`` et ``mrz_checksum_errors``).
"""

import numpy as np
import pytest

from app.services import ocr_service
from app.services.ocr_service import (
    _apply_exif_orientation,
    _classify_ocr_error,
    _compute_confidence,
    _mrz_date_to_iso,
    _parse_exif_tiff,
    _read_exif_orientation,
    _repair_mrz_field,
    _repair_mrz_lines,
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
    "mrz_repaired", "confidence",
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


# ===========================================================================
# EXIF orientation — cv2.imdecode l'ignore, une photo portrait serait
# analysée tournée. Parser maison (sans Pillow).
# ===========================================================================


def _make_jpeg_with_exif(app1_payload: bytes) -> bytes:
    """Enveloppe un payload APP1 dans un JPEG minimal (SOI + APP1)."""
    return b"\xff\xd8\xff\xe1" + (len(app1_payload) + 2).to_bytes(2, "big") + app1_payload


def _exif_tiff(endian: str, orientation: int) -> bytes:
    """Construit un bloc TIFF IFD0 avec le tag orientation (0x0112).

    ``endian`` = "LE" (``II``) ou "BE" (``MM``). La valeur SHORT count=1 est
    stockée inline : en big-endian c'est ``00 03 00 00`` (2 premiers octets
    du champ valeur), en little-endian ``06 00 00 00``.
    """
    if endian == "LE":
        value_field = orientation.to_bytes(2, "little") + b"\x00\x00"  # inline, 4 octets
        return (
            b"Exif\x00\x00"
            b"\x49\x49\x2a\x00\x08\x00\x00\x00"
            b"\x01\x00"
            b"\x12\x01\x03\x00\x01\x00\x00\x00"
            + value_field
            + b"\x00\x00\x00\x00"
        )
    # Le SHORT est stocké inline dans les 2 premiers octets du champ valeur,
    # dans l'ordre de l'endianness : BE 3 → 00 03 00 00 (idem LE 6 → 06 00 00 00).
    value_field = orientation.to_bytes(2, "big") + b"\x00\x00"
    return (
        b"Exif\x00\x00"
        b"\x4d\x4d\x00\x2a\x00\x00\x00\x08"
        b"\x00\x01"
        b"\x01\x12\x00\x03\x00\x00\x00\x01"
        + value_field
        + b"\x00\x00\x00\x00"
    )


class TestExifOrientation:
    def test_no_exif_returns_normal(self):
        """Absence d'EXIF (ou non-JPEG) → orientation 1 (no-op)."""
        assert _read_exif_orientation(b"not a jpeg") == 1
        assert _read_exif_orientation(b"\xff\xd8") == 1

    def test_little_endian_orientation_6(self):
        """iPhone-style portrait : orientation 6 (II) → lu correctement."""
        jpeg = _make_jpeg_with_exif(_exif_tiff("LE", 6))
        assert _read_exif_orientation(jpeg) == 6

    def test_big_endian_orientation_3(self):
        """Canon/DNG-style big-endian : orientation 3 → lu correctement."""
        jpeg = _make_jpeg_with_exif(_exif_tiff("BE", 3))
        assert _read_exif_orientation(jpeg) == 3

    def test_app1_after_jfif_app0(self):
        """APP1 recherché même quand un segment APP0 (JFIF) précède."""
        app0 = b"\xff\xd8\xff\xe0\x00\x10JFIF\x00\x01\x01\x00\x00\x01\x00\x01\x00\x00"
        jpeg = _make_jpeg_with_exif(_exif_tiff("LE", 8))
        assert _read_exif_orientation(app0 + jpeg[2:]) == 8

    def test_inline_short_value_little_endian(self):
        """Le parser lit bien la valeur inline (2 premiers octets du champ)."""
        assert _parse_exif_tiff(_exif_tiff("LE", 6)) == 6

    def test_apply_orientation_rotates(self):
        """6/8 (portrait) → dimensions échangées ; 3 → 180° ; inconnu → no-op."""
        img = np.zeros((2, 3), dtype=np.uint8)
        assert _apply_exif_orientation(img, 6).shape == (3, 2)
        assert _apply_exif_orientation(img, 8).shape == (3, 2)
        assert _apply_exif_orientation(img, 3).shape == (2, 3)
        assert _apply_exif_orientation(img, 1).shape == (2, 3)
        assert _apply_exif_orientation(img, 99).shape == (2, 3)


# ===========================================================================
# MRZ — réparation à UN caractère près des check digits
# ===========================================================================


class TestMrzRepair:
    """La réparation ne corrige qu'un écart UNIQUE ; un cas ambigu reste
    tel quel (pas de devinette → la carte garde son drapeau medium)."""

    def _date_plausible(self, yymmdd: str) -> bool:
        return _mrz_date_to_iso(yymmdd) is not None

    def test_unique_repair_restores_field(self):
        """Vraie date 260731 (2026-07-31), chiffre mal lu → 261731 (mois 17
        impossible) : une seule substitution rétablit une date valide."""
        fixed, ok = _repair_mrz_field("261731", "1", valid=self._date_plausible)
        assert ok is True
        assert fixed == "260731"

    def test_ambiguous_repair_refused(self):
        """Fixture réelle : '290722' avec check imprimé 2 → 5 candidats
        plausibles (ambigu) → aucune réparation (valeur intacte)."""
        fixed, ok = _repair_mrz_field("290722", "2", valid=self._date_plausible)
        assert ok is False
        assert fixed == "290722"

    def test_already_valid_is_noop(self):
        fixed, ok = _repair_mrz_field("260731", "1", valid=self._date_plausible)
        assert ok is True
        assert fixed == "260731"

    def test_missing_check_digit_is_noop(self):
        fixed, ok = _repair_mrz_field("U1234567", "<")
        assert ok is False
        assert fixed == "U1234567"

    def test_td1_lines_unique_expiry_repair(self):
        """Intégration TD1 : une ligne dont l'expiration a un chiffre mal lu
        est réparée (champ listé), les autres champs restent intacts."""
        line1 = "ISMARVSI99998<5U1234567<<<<<<"
        line2 = "8312055F2607311MAR<<<<<<<<<<<8"  # expiration 260731, check 1
        line3 = "ELSALAMIS<ZAINEB<<<<<<<<<<"
        bad = line2[:10] + "1" + line2[11:]  # 260731 → 261731 (mois 17)
        assert bad[8:14] == "261731"
        repaired_lines, repaired = _repair_mrz_lines([line1, bad, line3], "td1")
        assert "expiration_date" in repaired
        assert repaired_lines[1][8:14] == "260731"          # expiration corrigée
        assert repaired_lines[0][:15] == line1[:15]         # numéro doc intact
        assert repaired_lines[1][:8] == line2[:8]           # DOB + check + sexe intacts
        assert repaired_lines[1][15:18] == line2[15:18]     # nationalité intacte

    def test_td1_lines_valid_no_repair(self):
        """Des lignes déjà valides ne sont jamais touchées."""
        line1 = "ISMARVSI99998<5U1234567<<<<<<"
        line2 = "8312055F2607311MAR<<<<<<<<<<<8"
        line3 = "ELSALAMIS<ZAINEB<<<<<<<<<<"
        repaired_lines, repaired = _repair_mrz_lines([line1, line2, line3], "td1")
        assert repaired == []
        assert repaired_lines[1][8:14] == line2[8:14]
        assert repaired_lines[0][:15] == line1[:15]
