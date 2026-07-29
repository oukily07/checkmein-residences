"""Tests d'intégration pour l'API checkin — endpoint verify-field.

L'endpoint ``/api/v1/checkins/public/{id}/identity/verify-field`` est
stateless (le paramètre ``db`` n'est pas utilisé), ce qui permet de le
tester sans base de données réelle.  La fixture ``client`` dans conftest.py
override ``get_db`` avec ``None`` pour éviter la connexion PostgreSQL.
"""

import pytest

UUID_PLACEHOLDER = "00000000-0000-0000-0000-000000000000"
VERIFY_URL = f"/api/v1/checkins/public/{UUID_PLACEHOLDER}/identity/verify-field"


class TestVerifyFieldEndpoint:
    """POST /api/v1/checkins/public/{id}/identity/verify-field"""

    def test_exact_match(self, client):
        resp = client.post(VERIFY_URL, json={
            "field": "last_name",
            "user_input": "EL ALAMI",
            "ocr_value": "EL ALAMI",
        })
        assert resp.status_code == 200
        body = resp.json()
        assert body["field"] == "last_name"
        assert body["match"] is True
        assert body["distance"] == 0
        assert body["suggestion"] is None

    def test_exact_match_normalised(self, client):
        """La normalisation (accents, casse) est prise en compte côté backend."""
        resp = client.post(VERIFY_URL, json={
            "field": "first_name",
            "user_input": "Zaïneb",
            "ocr_value": "ZAINEB",
        })
        assert resp.status_code == 200
        body = resp.json()
        assert body["match"] is True
        assert body["distance"] == 0

    def test_close_match_with_suggestion(self, client):
        """Distance ≤ 35 % → suggestion retournée."""
        resp = client.post(VERIFY_URL, json={
            "field": "last_name",
            "user_input": "El Alami",
            "ocr_value": "ELSALAMIS",
        })
        assert resp.status_code == 200
        body = resp.json()
        assert body["match"] is False
        assert body["distance"] == 2
        assert body["suggestion"] == "ELSALAMIS"

    def test_distant_match_no_suggestion(self, client):
        """Distance > 35 % → pas de suggestion."""
        resp = client.post(VERIFY_URL, json={
            "field": "last_name",
            "user_input": "Jean Dupont",
            "ocr_value": "ELSALAMIS",
        })
        assert resp.status_code == 200
        body = resp.json()
        assert body["match"] is False
        assert body["distance"] == 9
        assert body["suggestion"] is None

    def test_no_ocr_value(self, client):
        """Si l'OCR n'a pas extrait le champ → match=None."""
        resp = client.post(VERIFY_URL, json={
            "field": "last_name",
            "user_input": "El Alami",
            "ocr_value": None,
        })
        assert resp.status_code == 200
        body = resp.json()
        assert body["match"] is None
        assert body["distance"] is None
        assert body["suggestion"] is None

    def test_empty_user_input(self, client):
        """user_input vide → pas de match, pas de suggestion."""
        resp = client.post(VERIFY_URL, json={
            "field": "last_name",
            "user_input": "",
            "ocr_value": "ELSALAMIS",
        })
        assert resp.status_code == 200
        body = resp.json()
        assert body["match"] is False
        # input vide = distance = len(ocr_value) = 9 → ratio 9/9 = 100 % > 35 %
        assert body["suggestion"] is None

    def test_missing_optional_field(self, client):
        """Tous les champs optionnels peuvent être absents."""
        resp = client.post(VERIFY_URL, json={"field": "last_name"})
        assert resp.status_code == 200
        body = resp.json()
        assert body["field"] == "last_name"
        assert body["match"] is None  # ocr_value absent
        assert body["distance"] is None

    def test_unknown_field_name(self, client):
        """Le nom du champ n'est pas validé côté serveur — c'est un string libre."""
        resp = client.post(VERIFY_URL, json={
            "field": "custom_field",
            "user_input": "test",
            "ocr_value": "TEST",
        })
        assert resp.status_code == 200
        body = resp.json()
        assert body["field"] == "custom_field"
        assert body["match"] is True  # normalisé : "test" == "TEST"

    def test_method_not_allowed(self, client):
        """GET n'est pas autorisé sur cet endpoint."""
        resp = client.get(VERIFY_URL)
        assert resp.status_code == 405

    def test_invalid_checkin_id(self, client):
        """Un UUID invalide dans le path → 422 (validation FastAPI)."""
        resp = client.post(
            "/api/v1/checkins/public/not-a-uuid/identity/verify-field",
            json={"field": "last_name", "user_input": "a", "ocr_value": "b"},
        )
        assert resp.status_code == 422
