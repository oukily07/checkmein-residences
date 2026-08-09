"""Tests du backend OCR AWS Textract (moteur « image → texte » en prod).

Le pipeline de parsing (MRZ TD1/TD3 + heuristiques nom/prénom) est inchangé :
seul le moteur d'extraction du texte brut change (Textract au lieu de DocTR).
Ces tests vérifient :

  - le choix du moteur (OCR_BACKEND auto/textract/doctr, creds AWS ou non)
  - la construction du texte brut depuis la réponse Blocks de Textract
  - l'extraction complète d'une CNIE via un Textract mocké (MRZ TD1 lu,
    nom/prénom parsés) — réutilise le vrai pipeline, sans charger torch
  - l'échec du backend (boto3 lève) → ocr_ok=False + code
    ``ocr_backend_unavailable`` lisible par le frontend
"""

import os

os.environ.setdefault("DATABASE_URL", "sqlite:///:memory:")
os.environ.setdefault("DATABASE_URL_MIGRATIONS", "sqlite:///:memory:")
os.environ.setdefault("SUPABASE_URL", "http://localhost:8000")
os.environ.setdefault("SUPABASE_SERVICE_ROLE_KEY", "test-key")
os.environ.setdefault("SUPABASE_ANON_KEY", "test-anon-key")
os.environ.setdefault("SUPABASE_JWT_SECRET", "test-jwt-secret")
os.environ.setdefault("RESEND_API_KEY", "test-resend-key")

import boto3
import pytest

from app.core.config import settings
from app.services.ocr_service import (
    OcrBackendUnavailable,
    _classify_ocr_error,
    _resolve_ocr_backend,
    _run_ocr,
    extract_identity_fields,
)

# Lignes MRZ TD1 réelles du verso de la CNIE de test (fixture
# cnie_maroc_verso.png) — utilisées comme réponse Textract mockée.
MRZ_TD1 = [
    "ISMARVSI99998<5U1234567<<<<<<",
    "8312055F2607311MAR<<<<<<<<<<<8",
    "ELSALAMIS<ZAINEB<<<<<<<<<<",
]


class FakeTextractClient:
    """Remplace boto3.client("textract", ...) : renvoie les lignes données."""

    def __init__(self, lines):
        self._lines = lines

    def detect_document_text(self, Document):
        blocks = [{"BlockType": "PAGE"}]
        for text in self._lines:
            blocks.append({"BlockType": "LINE", "Text": text})
        # Un mot (non-LINE) : _run_textract doit l'ignorer.
        blocks.append({"BlockType": "WORD", "Text": "ROYAUME"})
        return {"Blocks": blocks}


def _patch_textract(monkeypatch, lines):
    """Force OCR_BACKEND=textract et fait pointer boto3.client vers le fake."""
    monkeypatch.setattr(settings, "OCR_BACKEND", "textract")
    monkeypatch.setattr(boto3, "client", lambda *a, **k: FakeTextractClient(lines))


class TestResolveBackend:
    def test_auto_without_creds_uses_doctr(self, monkeypatch):
        monkeypatch.setattr(settings, "OCR_BACKEND", "auto")
        monkeypatch.delenv("AWS_ACCESS_KEY_ID", raising=False)
        monkeypatch.delenv("AWS_ACCESS_KEY", raising=False)
        assert _resolve_ocr_backend() == "doctr"

    def test_auto_with_creds_uses_textract(self, monkeypatch):
        monkeypatch.setattr(settings, "OCR_BACKEND", "auto")
        monkeypatch.setenv("AWS_ACCESS_KEY_ID", "AKIAEXAMPLE")
        assert _resolve_ocr_backend() == "textract"

    def test_forced_textract_even_without_creds(self, monkeypatch):
        monkeypatch.setattr(settings, "OCR_BACKEND", "textract")
        monkeypatch.delenv("AWS_ACCESS_KEY_ID", raising=False)
        assert _resolve_ocr_backend() == "textract"

    def test_forced_doctr_wins_over_creds(self, monkeypatch):
        monkeypatch.setattr(settings, "OCR_BACKEND", "doctr")
        monkeypatch.setenv("AWS_ACCESS_KEY_ID", "AKIAEXAMPLE")
        assert _resolve_ocr_backend() == "doctr"


class TestRunTextract:
    def test_builds_raw_text_from_line_blocks(self, monkeypatch):
        _patch_textract(monkeypatch, ["HELLO", "  WORLD  "])
        assert _run_ocr(b"fake-jpeg") == "HELLO\nWORLD"

    def test_word_blocks_and_empty_lines_ignored(self, monkeypatch):
        monkeypatch.setattr(settings, "OCR_BACKEND", "textract")
        monkeypatch.setattr(boto3, "client", lambda *a, **k: FakeTextractClient([]))
        assert _run_ocr(b"fake-jpeg") == ""

    def test_boto3_failure_raises_backend_unavailable(self, monkeypatch):
        def boom(*a, **k):
            raise RuntimeError("Connection closed by the remote host")

        monkeypatch.setattr(settings, "OCR_BACKEND", "textract")
        monkeypatch.setattr(boto3, "client", boom)
        with pytest.raises(OcrBackendUnavailable):
            _run_ocr(b"fake-jpeg")


class TestFullPipelineViaTextract:
    def test_cnie_back_parses_mrz(self, monkeypatch, cnie_verso_bytes):
        """CNIE vers : Textract mocké renvoie le MRZ TD1 → le pipeline local
        extrait numéro/DOB/nom/prénom, confiance high, ocr_ok=True."""
        _patch_textract(monkeypatch, MRZ_TD1)
        result = extract_identity_fields(cnie_verso_bytes, "national_id")

        assert result["ocr_ok"] is True
        assert result["mrz_source"] is True
        assert result["mrz_found"] is True
        assert result["mrz_valid"] is True
        assert result["confidence"] == "high"
        # ELSALAMIS / ZAINEB — au moins un nom est extrait de la 3e ligne.
        assert result["last_name"] or result["first_name"]
        # VSI99998 — numéro de document lu sur la 1re ligne.
        assert result["document_number"]
        # 831205 → 1983-12-05 sur la 2e ligne.
        assert result["date_of_birth"] and result["date_of_birth"].startswith("1983")
        # Le texte brut est bien remonté au frontend (champs éditables).
        assert "VSI99998" in (result["raw_text"] or "")

    def test_backend_failure_is_explicit(self, monkeypatch, cnie_verso_bytes):
        """boto3 lève → ocr_ok=False + code ocr_backend_unavailable, PAS un
        repli silencieux sur DocTR (la prod ne veut plus charger torch dans
        Railway) ni un échec d'analyse générique."""
        def boom(*a, **k):
            raise ConnectionError("AWS endpoint unreachable")

        monkeypatch.setattr(settings, "OCR_BACKEND", "textract")
        monkeypatch.setattr(boto3, "client", boom)
        result = extract_identity_fields(cnie_verso_bytes, "national_id")

        assert result["ocr_ok"] is False
        assert result["ocr_error_code"] == "ocr_backend_unavailable"
        assert result["ocr_error"]


class TestClassifyBackendError:
    def test_backend_unavailable_code(self):
        code, msg = _classify_ocr_error(OcrBackendUnavailable("boom"))
        assert code == "ocr_backend_unavailable"
        assert msg
