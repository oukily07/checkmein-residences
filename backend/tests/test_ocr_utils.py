"""Tests pour les utilitaires OCR — Levenshtein, verify_field, verify_all_fields."""

import pytest

from app.services.ocr_utils import (
    levenshtein,
    verify_all_fields,
    verify_field,
)

# ===========================================================================
# Levenshtein — edge cases
# ===========================================================================


class TestLevenshtein:
    def test_empty_strings(self):
        assert levenshtein("", "") == 0

    def test_empty_vs_nonempty(self):
        assert levenshtein("", "abc") == 3
        assert levenshtein("abc", "") == 3

    def test_identical(self):
        assert levenshtein("EL ALAMI", "EL ALAMI") == 0

    def test_single_substitution(self):
        assert levenshtein("abc", "abd") == 1

    def test_single_insertion(self):
        assert levenshtein("abc", "abcd") == 1

    def test_single_deletion(self):
        assert levenshtein("abcd", "abc") == 1

    def test_completely_different(self):
        assert levenshtein("AAAAA", "BBBBB") == 5

    def test_unicode(self):
        # Les accents sont traités comme des caractères distincts
        assert levenshtein("Zaïneb", "Zaineb") == 1

    def test_whitespace_sensitive(self):
        # Les espaces comptent comme des caractères
        assert levenshtein("EL ALAMI", "EL ALAMI ") == 1
        assert levenshtein("EL ALAMI", "ELALAMI") == 1

    def test_swap_optimisation(self):
        """Vérifie l'optimisation qui échange a et b si a est plus long."""
        assert levenshtein("abcdef", "abc") == 3  # a plus long que b
        assert levenshtein("abc", "abcdef") == 3  # b plus long que a (swap)


# ===========================================================================
# verify_field — comparaison avec suggestion
# ===========================================================================


class TestVerifyField:
    def test_exact_match(self):
        result = verify_field("EL ALAMI", "EL ALAMI")
        assert result == {"match": True, "distance": 0, "suggestion": None}

    def test_exact_match_lowercase(self):
        """La normalisation gère la casse différente."""
        result = verify_field("el alami", "EL ALAMI")
        assert result == {"match": True, "distance": 0, "suggestion": None}

    def test_exact_match_accented(self):
        """La normalisation gère les accents."""
        result = verify_field("Zaïneb", "ZAINEB")
        assert result == {"match": True, "distance": 0, "suggestion": None}

    def test_exact_match_punctuation(self):
        """La normalisation supprime la ponctuation."""
        result = verify_field("O'Brien", "OBRIEN")
        assert result == {"match": True, "distance": 0, "suggestion": None}

    def test_close_match_suggestion(self):
        """Distance ≤ 35 % → suggestion retournée."""
        # "ELSALAMIS" vs "EL ALAMI" : distance normalisée = 2 / 9 ≈ 22 % ≤ 35 %
        result = verify_field("El Alami", "ELSALAMIS")
        assert result["match"] is False
        assert result["distance"] == 2
        assert result["suggestion"] == "ELSALAMIS"

    def test_distant_match_no_suggestion(self):
        """Distance > 35 % → pas de suggestion."""
        result = verify_field("Jean Dupont", "ELSALAMIS")
        assert result["match"] is False
        assert result["distance"] == 9
        assert result["suggestion"] is None

    def test_no_ocr_value(self):
        """Si l'OCR n'a pas extrait le champ → match=None, pas de suggestion."""
        result = verify_field("El Alami", None)
        assert result == {"match": None, "distance": None, "suggestion": None}

    def test_empty_input(self):
        """Chaîne vide → pas de match, suggestion si l'OCR est court."""
        result = verify_field("", "A")
        # distance 1 / 1 = 100 % > 35 % → pas de suggestion
        assert result["match"] is False
        assert result["suggestion"] is None

    def test_custom_threshold(self):
        """Seuil personnalisé plus bas."""
        # "JEAN" vs "JEANNE": 2 / 6 ≈ 33 % — dépasse 20 %
        result = verify_field("JEAN", "JEANNE", threshold=0.20)
        assert result["suggestion"] is None

        # Même test avec seuil à 40 % → suggestion acceptée
        result = verify_field("JEAN", "JEANNE", threshold=0.40)
        assert result["suggestion"] == "JEANNE"

    def test_levenshtein_distance_correct(self):
        """Vérifie que la distance Levenshtein de base est correcte."""
        # "kitten" → "sitting" = 3 (classique)
        result = verify_field("kitten", "sitting", threshold=0.99)
        assert result["distance"] == 3

        # "abcdef" → "azced" = 3
        result = verify_field("abcdef", "azced", threshold=0.99)
        assert result["distance"] == 3


# ===========================================================================
# verify_all_fields — batch
# ===========================================================================


class TestVerifyAllFields:
    def test_all_match(self):
        ocr = {"first_name": "ZAINEB", "last_name": "EL ALAMI", "date_of_birth": "1983-12-05"}
        user = {"first_name": "Zaineb", "last_name": "El Alami", "date_of_birth": "1983-12-05"}
        results = verify_all_fields(user, ocr)

        assert results["first_name"]["match"] is True
        assert results["last_name"]["match"] is True
        assert results["date_of_birth"]["match"] is True

    def test_partial_input(self):
        """Champs manquants dans user_input sont ignorés."""
        ocr = {"first_name": "ZAINEB", "last_name": "ELSALAMIS", "nationality": "MAR", "gender": "F"}
        user = {"first_name": "Zaineb"}  # seulement first_name
        results = verify_all_fields(user, ocr)
        assert "first_name" in results
        assert "last_name" not in results  # pas fourni par l'utilisateur
        assert "nationality" not in results
        assert "gender" not in results

    def test_mix_match_mismatch(self):
        """Mélange de champs corrects et incorrects."""
        ocr = {"first_name": "ZAINEB", "last_name": "ESALAMI"}
        user = {"first_name": "Zaineb", "last_name": "EL ALAMI"}

        results = verify_all_fields(user, ocr)
        assert results["first_name"]["match"] is True
        assert results["last_name"]["match"] is False
        assert results["last_name"]["suggestion"] == "ESALAMI"
