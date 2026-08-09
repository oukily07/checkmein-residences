"""Tests du backend OCR Azure AI Document Intelligence (moteur « image → texte »).

Le pipeline de parsing (MRZ TD1/TD3 + heuristiques nom/prénom) est inchangé :
seul le moteur d'extraction du texte brut change (Azure `prebuilt-read` au lieu
de DocTR). Ces tests vérifient :

  - le choix du moteur (OCR_BACKEND auto/azure/doctr, ressource configurée ou non)
  - la construction du texte brut depuis la réponse AnalyzeResult d'Azure
  - l'extraction complète d'une CNIE via un Azure mocké (MRZ TD1 lu,
    nom/prénom parsés) — réutilise le vrai pipeline, sans charger torch
  - l'échec du backend (le client Azure lève) → ocr_ok=False + code
    ``ocr_backend_unavailable`` lisible par le frontend
"""

import os
from types import SimpleNamespace

os.environ.setdefault("DATABASE_URL", "sqlite:///:memory:")
os.environ.setdefault("DATABASE_URL_MIGRATIONS", "sqlite:///:memory:")
os.environ.setdefault("SUPABASE_URL", "http://localhost:8000")
os.environ.setdefault("SUPABASE_SERVICE_ROLE_KEY", "test-key")
os.environ.setdefault("SUPABASE_ANON_KEY", "test-anon-key")
os.environ.setdefault("SUPABASE_JWT_SECRET", "test-jwt-secret")
os.environ.setdefault("RESEND_API_KEY", "test-resend-key")

import pytest

from app.core.config import settings
from app.services.ocr_service import (
    OcrBackendUnavailable,
    _classify_ocr_error,
    _resolve_ocr_backend,
    _run_azure,
    _run_ocr,
    extract_identity_fields,
)

# Lignes MRZ TD1 réelles du verso de la CNIE de test (fixture
# cnie_maroc_verso.png) — utilisées comme réponse Azure mockée.
MRZ_TD1 = [
    "ISMARVSI99998<5U1234567<<<<<<",
    "8312055F2607311MAR<<<<<<<<<<<8",
    "ELSALAMIS<ZAINEB<<<<<<<<<<",
]

AZURE_ENDPOINT = "https://checkmein-ocr.cognitiveservices.azure.com/"


class FakeAzurePoller:
    """Résultat de begin_analyze_document : une page dont chaque ligne a .content."""

    def __init__(self, lines):
        self._lines = lines

    def result(self):
        page = SimpleNamespace(lines=[SimpleNamespace(content=t) for t in self._lines])
        return SimpleNamespace(pages=[page])


class FakeAzureClient:
    def __init__(self, lines):
        self._lines = lines

    def begin_analyze_document(self, model_id, body):
        # model_id == "prebuilt-read" ; body = AnalyzeDocumentRequest
        return FakeAzurePoller(self._lines)


def _patch_azure(monkeypatch, lines):
    """Force OCR_BACKEND=azure + ressource configurée et mocke le client Azure."""
    monkeypatch.setattr(settings, "OCR_BACKEND", "azure")
    monkeypatch.setattr(settings, "AZURE_OCR_ENDPOINT", AZURE_ENDPOINT)
    monkeypatch.setattr(settings, "AZURE_OCR_KEY", "fake-key")

    import azure.ai.documentintelligence as di

    monkeypatch.setattr(di, "DocumentIntelligenceClient", lambda *a, **k: FakeAzureClient(lines))


class TestResolveBackend:
    def test_auto_without_azure_uses_doctr(self, monkeypatch):
        monkeypatch.setattr(settings, "OCR_BACKEND", "auto")
        monkeypatch.setattr(settings, "AZURE_OCR_ENDPOINT", None)
        monkeypatch.setattr(settings, "AZURE_OCR_KEY", None)
        assert _resolve_ocr_backend() == "doctr"

    def test_auto_with_azure_uses_azure(self, monkeypatch):
        monkeypatch.setattr(settings, "OCR_BACKEND", "auto")
        monkeypatch.setattr(settings, "AZURE_OCR_ENDPOINT", AZURE_ENDPOINT)
        monkeypatch.setattr(settings, "AZURE_OCR_KEY", "fake-key")
        assert _resolve_ocr_backend() == "azure"

    def test_forced_azure_even_without_config(self, monkeypatch):
        monkeypatch.setattr(settings, "OCR_BACKEND", "azure")
        monkeypatch.setattr(settings, "AZURE_OCR_ENDPOINT", None)
        monkeypatch.setattr(settings, "AZURE_OCR_KEY", None)
        assert _resolve_ocr_backend() == "azure"

    def test_forced_doctr_wins_over_azure_config(self, monkeypatch):
        monkeypatch.setattr(settings, "OCR_BACKEND", "doctr")
        monkeypatch.setattr(settings, "AZURE_OCR_ENDPOINT", AZURE_ENDPOINT)
        monkeypatch.setattr(settings, "AZURE_OCR_KEY", "fake-key")
        assert _resolve_ocr_backend() == "doctr"


class TestRunAzure:
    def test_builds_raw_text_from_lines(self, monkeypatch):
        _patch_azure(monkeypatch, ["HELLO", "  WORLD  "])
        assert _run_ocr(b"fake-jpeg") == "HELLO\nWORLD"

    def test_empty_result_yields_empty_text(self, monkeypatch):
        _patch_azure(monkeypatch, [])
        assert _run_ocr(b"fake-jpeg") == ""

    def test_missing_config_raises_backend_unavailable(self, monkeypatch):
        monkeypatch.setattr(settings, "OCR_BACKEND", "azure")
        monkeypatch.setattr(settings, "AZURE_OCR_ENDPOINT", None)
        monkeypatch.setattr(settings, "AZURE_OCR_KEY", None)
        with pytest.raises(OcrBackendUnavailable):
            _run_azure(b"fake-jpeg")

    def test_azure_failure_raises_backend_unavailable(self, monkeypatch):
        def boom(*a, **k):
            raise ConnectionError("TLS handshake failed")

        monkeypatch.setattr(settings, "OCR_BACKEND", "azure")
        monkeypatch.setattr(settings, "AZURE_OCR_ENDPOINT", AZURE_ENDPOINT)
        monkeypatch.setattr(settings, "AZURE_OCR_KEY", "fake-key")

        import azure.ai.documentintelligence as di

        monkeypatch.setattr(di, "DocumentIntelligenceClient", boom)
        with pytest.raises(OcrBackendUnavailable):
            _run_ocr(b"fake-jpeg")


class TestFullPipelineViaAzure:
    def test_cnie_back_parses_mrz(self, monkeypatch, cnie_verso_bytes):
        """CNIE vers : Azure mocké renvoie le MRZ TD1 → le pipeline local
        extrait numéro/DOB/nom/prénom, confiance high, ocr_ok=True."""
        _patch_azure(monkeypatch, MRZ_TD1)
        result = extract_identity_fields(cnie_verso_bytes, "national_id")

        assert result["ocr_ok"] is True
        assert result["mrz_source"] is True
        assert result["mrz_found"] is True
        assert result["mrz_valid"] is True
        assert result["confidence"] == "high"
        # ELSALAMIS / ZAINEB — au moins un nom est extrait de la 3e ligne.
        assert result["last_name"] or result["first_name"]
        # U1234567 — la CNIE marocaine imprime au recto le numéro du champ
        # « personal number » du MRZ (positions 15-22) ; VSI99998 n'est que la
        # référence interne du champ « document number » (cf. _td1_document_number).
        assert result["document_number"] == "U1234567"
        # 831205 → 1983-12-05 sur la 2e ligne.
        assert result["date_of_birth"] and result["date_of_birth"].startswith("1983")
        # Le texte brut est bien remonté au frontend (champs éditables).
        assert "VSI99998" in (result["raw_text"] or "")

    def test_backend_failure_is_explicit(self, monkeypatch, cnie_verso_bytes):
        """Le client Azure lève → ocr_ok=False + code ocr_backend_unavailable,
        PAS un repli silencieux sur DocTR (la prod ne veut plus charger torch
        dans Railway) ni un échec d'analyse générique."""
        def boom(*a, **k):
            raise ConnectionError("Azure endpoint unreachable")

        monkeypatch.setattr(settings, "OCR_BACKEND", "azure")
        monkeypatch.setattr(settings, "AZURE_OCR_ENDPOINT", AZURE_ENDPOINT)
        monkeypatch.setattr(settings, "AZURE_OCR_KEY", "fake-key")

        import azure.ai.documentintelligence as di

        monkeypatch.setattr(di, "DocumentIntelligenceClient", boom)
        result = extract_identity_fields(cnie_verso_bytes, "national_id")

        assert result["ocr_ok"] is False
        assert result["ocr_error_code"] == "ocr_backend_unavailable"
        assert result["ocr_error"]


class TestClassifyBackendError:
    def test_backend_unavailable_code(self):
        code, msg = _classify_ocr_error(OcrBackendUnavailable("boom"))
        assert code == "ocr_backend_unavailable"
        assert msg
