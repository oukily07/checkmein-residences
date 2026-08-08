"""Tests du portail de sécurité de nom dans confirm_identity.

Vérifie que la carte scannée (champs OCR) — et en repli la saisie du
voyageur — est confrontée au nom réservé par l'hôte à la création de la
réservation :

  - égalité exacte (normalisée)           → confirmation OK
  - écart faible (typo OCR du même nom)   → confirmation OK + drapeau
                                             `booked_name` pour le host
  - écart net (carte d'un tiers)          → IdentityNameMismatchError,
                                             statut non vérifié

Utilise SQLite en mémoire (pattern de test_booking_service) et mocke l'email.
"""

import os
# Définir les vars d'env AVANT toute import de l'app
os.environ.setdefault("DATABASE_URL", "sqlite:///:memory:")
os.environ.setdefault("DATABASE_URL_MIGRATIONS", "sqlite:///:memory:")
os.environ.setdefault("SUPABASE_URL", "http://localhost:8000")
os.environ.setdefault("SUPABASE_SERVICE_ROLE_KEY", "test-key")
os.environ.setdefault("SUPABASE_ANON_KEY", "test-anon-key")
os.environ.setdefault("SUPABASE_JWT_SECRET", "test-jwt-secret")
os.environ.setdefault("RESEND_API_KEY", "test-resend-key")

import uuid
from unittest.mock import patch

import pytest
from sqlalchemy import create_engine, event
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.ext.compiler import compiles
from sqlalchemy.orm import Session

from app.db.base import Base
from app.models.checkin import CheckIn, CheckInStatus
from app.models.guest import Guest
from app.models.identity_document import DocumentType, IdentityDocument
from app.models.residence import Residence
from app.models.room import Room
from app.schemas.checkin import BookingCreateInput, IdentityConfirmInput
from app.services import booking_service, guest_flow_service


# SQLite ne sait pas compiler JSONB (Postgres-only). Pour la durée des tests,
# on lui fait émettre un simple "JSON" — la sérialisation du type est conservée.
@compiles(JSONB, "sqlite")
def _compile_jsonb_for_sqlite(type_, compiler, **kw):
    return "JSON"


@pytest.fixture(scope="module")
def engine():
    """SQLite in-memory avec seulement les tables nécessaires aux tests."""
    e = create_engine("sqlite:///:memory:", echo=False)

    @event.listens_for(e, "connect")
    def _set_sqlite_pragma(dbapi_connection, connection_record):
        cursor = dbapi_connection.cursor()
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.close()

    needed = {"residences", "rooms", "guests", "users", "check_ins", "identity_documents"}
    for name, table in Base.metadata.tables.items():
        if name in needed:
            table.create(bind=e)

    yield e
    Base.metadata.drop_all(bind=e)


@pytest.fixture
def db_session(engine):
    """Session transactionnelle isolée."""
    conn = engine.connect()
    trans = conn.begin()
    session = Session(bind=conn)
    yield session
    session.close()
    trans.rollback()
    conn.close()


@pytest.fixture
def residence(db_session):
    r = Residence(id=uuid.uuid4(), name="Test", is_active=True)
    db_session.add(r)
    db_session.flush()
    return r


@pytest.fixture
def room(db_session, residence):
    rm = Room(
        id=uuid.uuid4(),
        room_number="101",
        residence_id=residence.id,
        is_active=True,
        building_name="Salamanca 1",
        requires_identity_scan=True,
        requires_signature=True,
        access_code_reveal_mode="on_arrival",
    )
    db_session.add(rm)
    db_session.flush()
    return rm


@pytest.fixture
def room2(db_session, residence):
    """Seconde chambre, pour créer une réservation après une autre."""
    rm = Room(
        id=uuid.uuid4(),
        room_number="102",
        residence_id=residence.id,
        is_active=True,
    )
    db_session.add(rm)
    db_session.flush()
    return rm


@pytest.fixture(autouse=True)
def mock_email():
    """Mocke l'envoi d'email → le statut passe bien à LINK_SENT."""
    with patch("app.services.booking_service.email_service.send_booking_link_email") as m:
        m.return_value = {"message_id": "test-msg"}
        yield m


def _make_payload(room_id, guest_name="Jean Dupont"):
    return BookingCreateInput(
        room_id=room_id,
        access_code="1234#5678",
        guest_name=guest_name,
        guest_phone="+33612345678",
        guest_email="jean@example.com",
        number_of_guests=1,
    )


def _create_checkin(db_session, residence, room, guest_name="Jean Dupont"):
    """Réservation créée par l'hôte, email mocké → statut LINK_SENT."""
    return booking_service.create_booking(
        db_session, residence.id, None, _make_payload(room.id, guest_name)
    )


def _attach_document(db_session, residence, checkin_id, ocr: dict):
    """Attache une pièce d'identité scannée avec les champs OCR donnés."""
    doc = IdentityDocument(
        residence_id=residence.id,
        check_in_id=checkin_id,
        document_type=DocumentType.NATIONAL_ID,
        side="front",
        image_path="test/photo.jpg",
        parsed_fields=ocr,
    )
    db_session.add(doc)
    db_session.flush()
    return doc


def _confirm(db_session, residence, checkin_id, first, last):
    return guest_flow_service.confirm_identity(
        db_session,
        residence.id,
        checkin_id,
        IdentityConfirmInput(first_name=first, last_name=last),
    )


class TestBookedNameGate:
    def test_exact_match_verifies(self, db_session, residence, room):
        """Nom OCR == nom réservé → identité vérifiée, aucun drapeau."""
        c = _create_checkin(db_session, residence, room, guest_name="Jean Dupont")
        _attach_document(
            db_session, residence, c.id,
            {"first_name": "Jean", "last_name": "Dupont"},
        )
        checkin, mismatches = _confirm(db_session, residence, c.id, "Jean", "Dupont")
        assert checkin.status == CheckInStatus.IDENTITY_VERIFIED
        assert "booked_name" not in mismatches

    def test_accents_and_case_are_normalised(self, db_session, residence, room):
        """'Zaïneb' (réservé) vs 'ZAINEB' (OCR) → égalité normalisée."""
        c = _create_checkin(db_session, residence, room, guest_name="Zaïneb El Amrani")
        _attach_document(
            db_session, residence, c.id,
            {"first_name": "ZAINEB", "last_name": "EL AMRANI"},
        )
        checkin, mismatches = _confirm(db_session, residence, c.id, "ZAINEB", "EL AMRANI")
        assert checkin.status == CheckInStatus.IDENTITY_VERIFIED
        assert "booked_name" not in mismatches

    def test_small_ocr_typo_flags_but_verifies(self, db_session, residence, room):
        """Typo OCR du même nom (distance 1 sur 4) → confirmé + drapeau."""
        c = _create_checkin(db_session, residence, room, guest_name="Sara")
        _attach_document(
            db_session, residence, c.id,
            {"first_name": "Sana", "last_name": None},
        )
        checkin, mismatches = _confirm(db_session, residence, c.id, "Sana", "X")
        assert checkin.status == CheckInStatus.IDENTITY_VERIFIED
        assert mismatches.get("booked_name") is True

    def test_clear_mismatch_blocks_and_keeps_status(self, db_session, residence, room):
        """Carte d'un tiers → IdentityNameMismatchError, statut non vérifié,
        nom réservé préservé, drapeau enregistré sur le document."""
        c = _create_checkin(db_session, residence, room, guest_name="Jean Dupont")
        doc = _attach_document(
            db_session, residence, c.id,
            {"first_name": "Ahmed", "last_name": "Alami"},
        )
        with pytest.raises(guest_flow_service.IdentityNameMismatchError):
            _confirm(db_session, residence, c.id, "Ahmed", "Alami")
        db_session.refresh(c)
        assert c.status == CheckInStatus.LINK_SENT  # jamais passé à IDENTITY_VERIFIED
        guest = db_session.query(Guest).filter(Guest.id == c.guest_id).first()
        assert guest.first_name == "Jean"  # nom réservé préservé (non écrasé)
        assert guest.last_name == "Dupont"
        db_session.refresh(doc)
        assert doc.mismatch_fields == {"booked_name": True}

    def test_ocr_name_missing_falls_back_to_payload(self, db_session, residence, room, room2):
        """Pas de nom lu par l'OCR → la saisie est comparée au réservé."""
        c = _create_checkin(db_session, residence, room, guest_name="Jean Dupont")
        _attach_document(db_session, residence, c.id, {"document_number": "A123"})
        # Saisie cohérente avec la réservation → OK
        checkin, mismatches = _confirm(db_session, residence, c.id, "Jean", "Dupont")
        assert checkin.status == CheckInStatus.IDENTITY_VERIFIED
        # Saisie d'un autre nom → blocage (sur une seconde chambre)
        c2 = _create_checkin(db_session, residence, room2, guest_name="Jean Dupont")
        _attach_document(db_session, residence, c2.id, {"document_number": "A123"})
        with pytest.raises(guest_flow_service.IdentityNameMismatchError):
            _confirm(db_session, residence, c2.id, "Ahmed", "Alami")

    def test_single_word_booking_extra_card_name_flags(self, db_session, residence, room):
        """Hôte ne saisit qu'un seul mot ('Jean') ; la carte porte un nom de
        famille en plus ('Jean Dupont'). Le nom réservé (un seul champ) est
        bien couvert par la carte, mais la carte en dit plus que la réservation
        → drapeau (pas de blocage), le host voit l'écart.
        (Avant : le nom de famille non réservé était ignoré sans drapeau.)"""
        c = _create_checkin(db_session, residence, room, guest_name="Jean")
        _attach_document(
            db_session, residence, c.id,
            {"first_name": "Jean", "last_name": "Dupont"},
        )
        checkin, mismatches = _confirm(db_session, residence, c.id, "Jean", "Dupont")
        assert checkin.status == CheckInStatus.IDENTITY_VERIFIED
        assert mismatches.get("booked_name") is True

    def test_full_name_in_single_field_exact_match_ok(self, db_session, residence, room):
        """Bug réel : le nom complet réservé vit dans un seul champ
        (``guest.first_name="Carlos García"``, ``guest.last_name`` vide),
        l'OCR le lit découpé ('CARLOS' / 'GARCIA'). Avant : la branche
        prénom-seul comparait 'CARLOS' contre 'CARLOS GARCIA' → drapeau à
        tort à chaque réservation. Maintenant : comparaison sur TOUT le nom
        → OK, aucun drapeau."""
        c = _create_checkin(db_session, residence, room, guest_name="Carlos")
        guest = db_session.query(Guest).filter(Guest.id == c.guest_id).first()
        # Simule un stockage « nom complet dans un seul champ » (ex. réservation
        # importée/ancienne) : le nom de famille n'est pas isolé.
        guest.first_name = "Carlos García"
        guest.last_name = None
        db_session.flush()
        _attach_document(
            db_session, residence, c.id,
            {"first_name": "CARLOS", "last_name": "GARCIA"},
        )
        checkin, mismatches = _confirm(db_session, residence, c.id, "CARLOS", "GARCIA")
        assert checkin.status == CheckInStatus.IDENTITY_VERIFIED
        assert "booked_name" not in mismatches

    def test_full_name_in_single_field_other_person_blocks(self, db_session, residence, room):
        """Même scénario (nom complet dans un seul champ) mais carte d'un
        tiers → le nom de famille différent ('FERNANDEZ' vs réservé 'GARCIA')
        produit un écart net des deux côtés → BLOCAGE, pas de faille."""
        c = _create_checkin(db_session, residence, room, guest_name="Carlos")
        guest = db_session.query(Guest).filter(Guest.id == c.guest_id).first()
        guest.first_name = "Carlos García"
        guest.last_name = None
        db_session.flush()
        _attach_document(
            db_session, residence, c.id,
            {"first_name": "CARLOS", "last_name": "FERNANDEZ"},
        )
        with pytest.raises(guest_flow_service.IdentityNameMismatchError):
            _confirm(db_session, residence, c.id, "CARLOS", "FERNANDEZ")

    def test_civil_title_is_neutralised(self, db_session, residence, room):
        """'M. Dupont' réservé → le titre 'M.' est ignoré, 'Dupont' comparé."""
        c = _create_checkin(db_session, residence, room, guest_name="M. Dupont")
        _attach_document(
            db_session, residence, c.id,
            {"first_name": "Jean", "last_name": "Dupont"},
        )
        checkin, _ = _confirm(db_session, residence, c.id, "Jean", "Dupont")
        assert checkin.status == CheckInStatus.IDENTITY_VERIFIED

    def test_compound_name_different_split_ok(self, db_session, residence, room):
        """Nom composé découpé autrement ('Mohamed El Amrani' réservé, OCR
        'MOHAMED'/'EL AMRANI') → nom complet identique → OK."""
        c = _create_checkin(db_session, residence, room, guest_name="Mohamed El Amrani")
        _attach_document(
            db_session, residence, c.id,
            {"first_name": "MOHAMED", "last_name": "EL AMRANI"},
        )
        checkin, mismatches = _confirm(db_session, residence, c.id, "MOHAMED", "EL AMRANI")
        assert checkin.status == CheckInStatus.IDENTITY_VERIFIED
        assert "booked_name" not in mismatches

    def test_similar_but_different_compound_name_blocks(self, db_session, residence, room):
        """Nom complet proche mais nom de famille différent ('Ahmed Ben Ahmed'
        réservé, 'Ahmed Ben Alami' scanné) → blocage, pas de faille."""
        c = _create_checkin(db_session, residence, room, guest_name="Ahmed Ben Ahmed")
        _attach_document(
            db_session, residence, c.id,
            {"first_name": "AHMED", "last_name": "BEN ALAMI"},
        )
        with pytest.raises(guest_flow_service.IdentityNameMismatchError):
            _confirm(db_session, residence, c.id, "AHMED", "BEN ALAMI")

    def test_reversed_compound_name_ok(self, db_session, residence, room):
        """Nom composé inversé par l'OCR ('EL AMRANI'/'MOHAMED' au lieu de
        'Mohamed'/'El Amrani') → même personne → OK, pas de blocage."""
        c = _create_checkin(db_session, residence, room, guest_name="Mohamed El Amrani")
        _attach_document(
            db_session, residence, c.id,
            {"first_name": "EL AMRANI", "last_name": "MOHAMED"},
        )
        checkin, mismatches = _confirm(db_session, residence, c.id, "EL AMRANI", "MOHAMED")
        assert checkin.status == CheckInStatus.IDENTITY_VERIFIED
        assert "booked_name" not in mismatches

    def test_middle_name_omitted_flags_not_blocks(self, db_session, residence, room):
        """Prénom composé réservé ('Jean Pierre Dupont') lu sans le second
        prénom ('JEAN'/'DUPONT') → drapeau, PAS de blocage."""
        c = _create_checkin(db_session, residence, room, guest_name="Jean Pierre Dupont")
        _attach_document(
            db_session, residence, c.id,
            {"first_name": "JEAN", "last_name": "DUPONT"},
        )
        checkin, mismatches = _confirm(db_session, residence, c.id, "JEAN", "DUPONT")
        assert checkin.status == CheckInStatus.IDENTITY_VERIFIED
        assert mismatches.get("booked_name") is True

    def test_extra_first_name_on_card_flags_not_blocks(self, db_session, residence, room):
        """Un prénom en plus sur la carte ('JEAN PIERRE'/'DUPONT' vs réservé
        'Jean Dupont') → drapeau, PAS de blocage."""
        c = _create_checkin(db_session, residence, room, guest_name="Jean Dupont")
        _attach_document(
            db_session, residence, c.id,
            {"first_name": "JEAN PIERRE", "last_name": "DUPONT"},
        )
        checkin, mismatches = _confirm(db_session, residence, c.id, "JEAN PIERRE", "DUPONT")
        assert checkin.status == CheckInStatus.IDENTITY_VERIFIED
        assert mismatches.get("booked_name") is True

    def test_override_name_gate_allows_mismatch_but_flags(self, db_session, residence, room):
        """Quand un guest clique explicitement « Continuer quand même » pour un nom différent,
        le portail le laisse confirmer quand même (statut vérifié), mais le document
        est marqué mismatch (l'hôte voit l'écart)."""
        from app.schemas.checkin import IdentityConfirmInput
        c = _create_checkin(db_session, residence, room, guest_name="Jean Dupont")
        doc = _attach_document(
            db_session, residence, c.id,
            {"first_name": "Ahmed", "last_name": "Alami"},
        )
        payload = IdentityConfirmInput(
            first_name="Ahmed",
            last_name="Alami",
            override_name_gate=True,
        )
        checkin, mismatches = guest_flow_service.confirm_identity(
            db_session, residence.id, c.id, payload,
        )
        assert checkin.status == CheckInStatus.IDENTITY_VERIFIED
        assert mismatches.get("booked_name") is True
        db_session.refresh(doc)
        assert doc.mismatch_fields == {"booked_name": True}

    def test_override_name_gate_false_blocks(self, db_session, residence, room):
        """Le comportement par défaut (override_name_gate=false) bloque quand le nom est différent."""
        from app.schemas.checkin import IdentityConfirmInput
        c = _create_checkin(db_session, residence, room, guest_name="Jean Dupont")
        doc = _attach_document(
            db_session, residence, c.id,
            {"first_name": "Ahmed", "last_name": "Alami"},
        )
        payload = IdentityConfirmInput(
            first_name="Ahmed",
            last_name="Alami",
            override_name_gate=False,
        )
        with pytest.raises(guest_flow_service.IdentityNameMismatchError):
            guest_flow_service.confirm_identity(db_session, residence.id, c.id, payload)
        db_session.refresh(c)
        assert c.status == CheckInStatus.LINK_SENT
        assert doc.mismatch_fields == {"booked_name": True}


class TestMoroccanNameParticles:
    def test_merged_arabic_particle_matches(self, db_session, residence, room):
        """L'OCR lit 'BENALI' en UN mot là où l'hôte a saisi 'Ben Ali' :
        la particule est découpée symétriquement des deux côtés → identité
        vérifiée, aucun faux blocage (ni drapeau)."""
        c = _create_checkin(db_session, residence, room, guest_name="Ahmed Ben Ali")
        _attach_document(
            db_session, residence, c.id,
            {"first_name": "AHMED", "last_name": "BENALI"},
        )
        checkin, mismatches = _confirm(db_session, residence, c.id, "AHMED", "BENALI")
        assert checkin.status == CheckInStatus.IDENTITY_VERIFIED
        assert "booked_name" not in mismatches

    def test_particle_difference_flags_not_blocks(self, db_session, residence, room):
        """Carte 'EL AMRANI' vs réservé 'Amrani' : la particule 'EL' en plus ne
        bloque pas (même famille) — elle drape l'écart pour l'hôte."""
        c = _create_checkin(db_session, residence, room, guest_name="Mohamed Amrani")
        _attach_document(
            db_session, residence, c.id,
            {"first_name": "MOHAMED", "last_name": "EL AMRANI"},
        )
        checkin, mismatches = _confirm(db_session, residence, c.id, "MOHAMED", "EL AMRANI")
        assert checkin.status == CheckInStatus.IDENTITY_VERIFIED
        assert mismatches.get("booked_name") is True

    def test_particle_does_not_mask_different_family(self, db_session, residence, room):
        """Alami vs Amrani — des familles différentes malgré des particules
        proches ('al-' / 'am-') → blocage, la particule ne crée pas de faille."""
        c = _create_checkin(db_session, residence, room, guest_name="Mohamed Alami")
        _attach_document(
            db_session, residence, c.id,
            {"first_name": "MOHAMED", "last_name": "EL AMRANI"},
        )
        with pytest.raises(guest_flow_service.IdentityNameMismatchError):
            _confirm(db_session, residence, c.id, "MOHAMED", "EL AMRANI")

    def test_particle_alone_never_blocks_discriminant(self, db_session, residence, room):
        """Réservé 'BEN ALI' avec le nom de famille explicite, OCR 'BENALI' :
        le discriminant « famille scannée absente du réservé » saute la
        particule 'ben' et voit 'ali' couvert → pas de blocage."""
        c = _create_checkin(db_session, residence, room, guest_name="Karim Ben Ali")
        _attach_document(
            db_session, residence, c.id,
            {"first_name": "KARIM", "last_name": "BENALI"},
        )
        checkin, mismatches = _confirm(db_session, residence, c.id, "KARIM", "BENALI")
        assert checkin.status == CheckInStatus.IDENTITY_VERIFIED
        assert "booked_name" not in mismatches


class TestIdentityDocumentRequiredGuard:
    def test_confirm_without_document_blocks_when_scan_required(self, db_session, residence, room):
        """Aucune pièce scannée sur un appartement qui exige le scan → refus,
        statut non vérifié (le portail ne peut pas être contourné)."""
        c = _create_checkin(db_session, residence, room, guest_name="Jean Dupont")
        with pytest.raises(guest_flow_service.IdentityDocumentRequiredError):
            _confirm(db_session, residence, c.id, "Jean", "Dupont")
        db_session.refresh(c)
        assert c.status == CheckInStatus.LINK_SENT  # jamais passé à IDENTITY_VERIFIED

    def test_confirm_without_document_ok_when_scan_not_required(self, db_session, residence):
        """Appartement sans scan obligatoire → la confirmation sans pièce
        reste possible (rien à confronter, statut vérifié)."""
        rm = Room(
            id=uuid.uuid4(),
            room_number="103",
            residence_id=residence.id,
            is_active=True,
            requires_identity_scan=False,
        )
        db_session.add(rm)
        db_session.flush()
        c = _create_checkin(db_session, residence, rm, guest_name="Jean Dupont")
        checkin, mismatches = _confirm(db_session, residence, c.id, "Jean", "Dupont")
        assert checkin.status == CheckInStatus.IDENTITY_VERIFIED
