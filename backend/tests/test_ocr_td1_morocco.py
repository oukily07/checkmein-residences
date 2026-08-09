"""Régression MRZ TD1 sur la CNIE marocaine — bugs vus en prod (2026-08-09).

Le scan réel (verso) lisait le MRZ parfaitement (checksums OK, confidence high)
mais rendait des valeurs que le guest jugeait fausses :

1. **Date d'expiration 1932-12-16 au lieu de 2032-12-16** — le seuil de siècle
   ``(now+5) % 100`` transformait ``321216`` en 1932 dès que l'échéance
   dépassait +5 ans. Le choix du siècle doit dépendre du TYPE de champ
   (naissance → toujours passée ; expiration → récente/future).

2. **N° de document « totalement faux »** — sur la CNIE marocaine le N° imprimé
   au recto (celui que le guest connaît, ex. ``X453617``) vit dans le champ
   *personal number* du MRZ (positions 15-22), pas dans le champ *document
   number* (5-13) qui contient une référence interne différente (ex. ``OPI814H5``).

Les tests ci-dessous utilisent les LIGNES RÉELLES du scan prod (OUKESSOU
ILYASS) pour verrouiller le comportement attendu.
"""

import os

os.environ.setdefault("DATABASE_URL", "sqlite:///:memory:")
os.environ.setdefault("DATABASE_URL_MIGRATIONS", "sqlite:///:memory:")
os.environ.setdefault("SUPABASE_URL", "http://localhost:8000")
os.environ.setdefault("SUPABASE_SERVICE_ROLE_KEY", "test-key")
os.environ.setdefault("SUPABASE_ANON_KEY", "test-anon-key")
os.environ.setdefault("SUPABASE_JWT_SECRET", "test-jwt-secret")
os.environ.setdefault("RESEND_API_KEY", "test-resend-key")

from app.services.ocr_service import _mrz_date_to_iso, _parse_td1_fields

# Lignes MRZ TD1 RÉELLES du verso de la CNIE de prod (OUKESSOU ILYASS) :
#   ligne 1 : doc_number=OPI814H5, check=8, personal_number=X453617
#   ligne 2 : DOB 070527 → 2007-05-27, sexe M, expiration 321216 → 2032-12-16
#   ligne 3 : OUKESSOU << ILYASS
PROD_LINE1 = "IDMAROPI814H5<8X453617<<<<<<<<"
PROD_LINE2 = "0705279M3212161MAR<<<<<<<<<<<3"
PROD_LINE3 = "OUKESSOU<<ILYASS<<<<<<<<<<<<<<"


class TestMrzDateCentury:
    """Le siècle d'une date MRZ (YYMMDD) dépend du type de champ."""

    def test_expiry_2032_not_1932(self):
        """Le bug réel : l'expiration 321216 doit donner 2032, jamais 1932."""
        assert _mrz_date_to_iso("321216", kind="expiry") == "2032-12-16"

    def test_birth_1983(self):
        assert _mrz_date_to_iso("831205", kind="birth") == "1983-12-05"

    def test_birth_recent_is_2000s(self):
        assert _mrz_date_to_iso("070527", kind="birth") == "2007-05-27"

    def test_birth_in_future_is_1900s(self):
        """Naissance 2032 impossible → interprétée 1932."""
        assert _mrz_date_to_iso("320101", kind="birth") == "1932-01-01"

    def test_expiry_recent_past_is_2000s(self):
        """Carte expirée il y a < 10 ans → toujours 2000s (ex. 2026)."""
        assert _mrz_date_to_iso("260731", kind="expiry") == "2026-07-31"

    def test_expiry_old_past_is_1900s(self):
        assert _mrz_date_to_iso("601231", kind="expiry") == "1960-12-31"

    def test_invalid_date_still_none(self):
        """Le siècle ne masque jamais une date syntaxiquement impossible."""
        assert _mrz_date_to_iso("291332", kind="expiry") is None
        assert _mrz_date_to_iso("321300", kind="birth") is None


class TestTd1MoroccanDocumentNumber:
    """Le N° CNIE imprimé au recto = champ personal number du MRZ (MAR)."""

    def test_prod_card_uses_printed_personal_number(self):
        """Scan prod : le numéro rendu est X453617 (celui de la carte), pas
        la référence interne OPI814H5 du champ document number."""
        fields = _parse_td1_fields([PROD_LINE1, PROD_LINE2, PROD_LINE3])
        assert fields["document_number"] == "X453617"
        assert fields["last_name"] == "OUKESSOU"
        assert fields["first_name"] == "ILYASS"
        assert fields["date_of_birth"] == "2007-05-27"
        assert fields["gender"] == "male"
        assert fields["expiration_date"] == "2032-12-16"

    def test_other_states_keep_document_number_field(self):
        """Carte d'un autre pays : le champ document number reste la référence."""
        line1 = "IDFRA1123456785P1234567<<<<<<<"  # doc_number=112345678, perso=P1234567
        fields = _parse_td1_fields(
            [line1, "7001011M2501011FRA<<<<<<<<<<<<<4", "DUPONT<<JEAN<<<<<<<<<<<<<<<<<<<<"]
        )
        assert fields["document_number"] == "112345678"

    def test_morocco_personal_number_non_cin_falls_back(self):
        """Personal number vide (tout filler) → repli sur le champ document number."""
        line1 = "IDMARVSI99998<5<<<<<<<<<<<<<<<<<"
        fields = _parse_td1_fields(
            [line1, "8312055F2907221MAR<<<<<<<<<<<<<4", "ELSALAMIS<ZAINEB<<<<<<<<<<"]
        )
        assert fields["document_number"] == "VSI99998"
