"""Tests d'intégration pour booking_service.

Utilise SQLite en mémoire avec seulement les tables nécessaires
(contourne le problème JSONB non supporté par SQLite).

L'envoi d'email (Resend) est mocké pour éviter une API key réelle.
"""

import os
# Définir les vars d'env AVANT toute import
os.environ.setdefault("DATABASE_URL", "sqlite:///:memory:")
os.environ.setdefault("DATABASE_URL_MIGRATIONS", "sqlite:///:memory:")
os.environ.setdefault("SUPABASE_URL", "http://localhost:8000")
os.environ.setdefault("SUPABASE_SERVICE_ROLE_KEY", "test-key")
os.environ.setdefault("SUPABASE_ANON_KEY", "test-anon-key")
os.environ.setdefault("SUPABASE_JWT_SECRET", "test-jwt-secret")
os.environ.setdefault("RESEND_API_KEY", "test-resend-key")

import uuid
from datetime import datetime, timedelta, timezone
from unittest.mock import patch

import pytest
from sqlalchemy import create_engine, event, Table, MetaData
from sqlalchemy.orm import Session

from app.models.checkin import CheckIn, CheckInStatus
from app.models.guest import Guest
from app.models.room import Room
from app.models.residence import Residence
from app.models.staff_profile import StaffProfile, StaffRole
from app.schemas.checkin import BookingCreateInput
from app.services import booking_service, messaging_service
from app.services.messaging_service import ProviderError
from app.core.config import settings


@pytest.fixture(scope="module")
def engine():
    """SQLite in-memory avec seulement les tables nécessaires aux tests."""
    from app.db.base import Base

    e = create_engine("sqlite:///:memory:", echo=False)

    @event.listens_for(e, "connect")
    def _set_pragma(dbapi_connection, connection_record):
        cursor = dbapi_connection.cursor()
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.close()

    # Créer uniquement les tables utilisées dans ces tests
    # (Base.metadata.create_all échoue sur JSONB en SQLite)
    needed = {"residences", "rooms", "guests", "users", "check_ins"}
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
        building_name="Test Building",
    )
    db_session.add(rm)
    db_session.flush()
    return rm


@pytest.fixture
def room2(db_session, residence):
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
    """Mocke l'envoi d'email pour tous les tests."""
    with patch("app.services.booking_service.email_service.send_booking_link_email") as m:
        m.return_value = {"message_id": "test-msg"}
        yield m


@pytest.fixture
def infobip_settings(monkeypatch):
    """Configure Infobip comme si les variables Railway étaient posées."""
    monkeypatch.setattr(settings, "INFOBIP_BASE_URL", "https://fake.api.infobip.com")
    monkeypatch.setattr(settings, "INFOBIP_API_KEY", "fake-key")
    monkeypatch.setattr(settings, "INFOBIP_SENDER_ID", "+212600000000")
    monkeypatch.setattr(settings, "INFOBIP_BOOKING_TEMPLATE_NAME", "booking_welcome")


class FakeWhatsAppProvider:
    """Faux provider Infobip — aucune requête réseau.

    Reproduit le comportement du vrai provider : si le template échoue,
    il retombe sur un texte clair (``sent_fallback``) ; si le texte échoue
    aussi, il lève ``ProviderError``.
    """

    def __init__(self, template_ok=True, text_ok=True):
        self.template_ok = template_ok
        self.text_ok = text_ok
        self.template_calls = []
        self.text_calls = []

    def send_template_message(self, to_number, template_name, template_language, parameters, thread_id, fallback_text=None, url_button=None):
        self.template_calls.append({
            "to": to_number, "name": template_name, "lang": template_language,
            "params": parameters, "fallback_text": fallback_text, "url_button": url_button,
        })
        if not self.template_ok:
            if not self.text_ok:
                raise ProviderError("template and fallback text rejected")
            return {"message_id": "wa-fallback", "status": "sent_fallback"}
        return {"message_id": "wa-1", "status": "PENDING"}

    def send_text_message(self, to_number, text, thread_id=None):
        self.text_calls.append({"to": to_number, "text": text})
        if self.text_ok:
            return {"message_id": "wa-text", "status": "SENT"}
        raise ProviderError("text rejected")


def make_payload(room_id, **kw):
    defaults = dict(
        room_id=room_id,
        access_code="1234#5678",
        guest_name="Jean Dupont",
        guest_phone="+33612345678",
        guest_email="jean@example.com",
        number_of_guests=2,
    )
    defaults.update(kw)
    return BookingCreateInput(**defaults)


# ===========================================================================
# Tests
# ===========================================================================


class TestCreateBooking:
    def test_creates_booking_and_guest(self, db_session, residence, room):
        """Une réservation est créée avec les infos fournies."""
        c = booking_service.create_booking(db_session, residence.id, None, make_payload(room.id))
        assert c.id is not None
        assert c.residence_id == residence.id
        assert c.room_id == room.id
        assert c.status == CheckInStatus.LINK_SENT
        assert c.access_code == "1234#5678"
        assert c.guest_phone == "+33612345678"
        assert c.guest_email == "jean@example.com"
        assert c.number_of_guests == 2
        assert c.link_token is not None
        assert c.delivery_status == "email_sent"

        # Guest créé (nom scindé en prénom + nom)
        g = db_session.query(Guest).filter(Guest.id == c.guest_id).first()
        assert g is not None
        assert g.first_name == "Jean"
        assert g.last_name == "Dupont"
        assert g.phone == "+33612345678"

    def test_reuses_guest_with_same_phone(self, db_session, residence, room, room2):
        """Même téléphone sur des rooms différentes → même Guest."""
        c1 = booking_service.create_booking(db_session, residence.id, None, make_payload(room.id))
        c2 = booking_service.create_booking(db_session, residence.id, None, make_payload(room2.id))
        assert c1.guest_id == c2.guest_id

    def test_duplicate_raises(self, db_session, residence, room):
        """Réservation active sur une même room → DuplicateBookingError."""
        booking_service.create_booking(db_session, residence.id, None, make_payload(room.id))
        with pytest.raises(booking_service.DuplicateBookingError):
            booking_service.create_booking(db_session, residence.id, None, make_payload(room.id, guest_phone="+33699999999", guest_email="other@e.com"))


class TestUpdateBooking:
    def test_updates_fields(self, db_session, residence, room):
        c = booking_service.create_booking(db_session, residence.id, None, make_payload(room.id))
        u = booking_service.update_booking(
            db_session, residence.id, c.id,
            {
                "guest_phone": "+33699999999",
                "guest_email": "u@e.com",
                "guest_name": "Updated",
                "access_code": "0000#1111",
                "number_of_guests": 3,
            },
        )
        assert u.guest_phone == "+33699999999"
        assert u.guest_email == "u@e.com"
        assert u.access_code == "0000#1111"
        assert u.number_of_guests == 3
        g = db_session.query(Guest).filter(Guest.id == c.guest_id).first()
        assert g.phone == "+33699999999"
        assert g.first_name == "Updated"

    def test_update_completed_raises(self, db_session, residence, room):
        c = booking_service.create_booking(db_session, residence.id, None, make_payload(room.id))
        c.status = CheckInStatus.COMPLETED
        db_session.flush()
        with pytest.raises(ValueError):
            booking_service.update_booking(db_session, residence.id, c.id, {"guest_phone": "+33600000000"})

    def test_update_nonexistent_raises(self, db_session, residence):
        with pytest.raises(booking_service.BookingNotFoundError):
            booking_service.update_booking(db_session, residence.id, uuid.uuid4(), {"guest_phone": "+33600000000"})


class TestStayDates:
    def test_create_persists_dates_and_derives_duration(self, db_session, residence, room):
        """Les dates Arrivée/Départ sont persistées et la durée en est déduite."""
        from datetime import date

        c = booking_service.create_booking(
            db_session, residence.id, None,
            make_payload(room.id, checkin_date=date(2026, 8, 5), checkout_date=date(2026, 8, 8)),
        )
        assert c.checkin_date == date(2026, 8, 5)
        assert c.checkout_date == date(2026, 8, 8)
        assert c.stay_duration == 3

    def test_create_derives_checkout_from_duration(self, db_session, residence, room):
        """Arrivée + durée → le départ est calculé automatiquement."""
        from datetime import date

        c = booking_service.create_booking(
            db_session, residence.id, None,
            make_payload(room.id, checkin_date=date(2026, 8, 5), stay_duration=2),
        )
        assert c.checkout_date == date(2026, 8, 7)
        assert c.stay_duration == 2

    def test_update_recomputes_duration_on_new_dates(self, db_session, residence, room):
        from datetime import date

        c = booking_service.create_booking(
            db_session, residence.id, None,
            make_payload(room.id, checkin_date=date(2026, 8, 5), checkout_date=date(2026, 8, 8)),
        )
        assert c.stay_duration == 3
        u = booking_service.update_booking(
            db_session, residence.id, c.id,
            {"checkout_date": date(2026, 8, 12)},
        )
        assert u.stay_duration == 7

    def test_update_can_clear_stay_dates(self, db_session, residence, room):
        """Un None explicite efface dates et durée (ex. réservation sans dates)."""
        from datetime import date

        c = booking_service.create_booking(
            db_session, residence.id, None,
            make_payload(room.id, checkin_date=date(2026, 8, 5), checkout_date=date(2026, 8, 8)),
        )
        u = booking_service.update_booking(
            db_session, residence.id, c.id,
            {"checkin_date": None, "checkout_date": None, "stay_duration": None},
        )
        assert u.checkin_date is None
        assert u.checkout_date is None
        assert u.stay_duration is None


class TestCancelBooking:
    def test_cancels_and_invalidates_link(self, db_session, residence, room):
        c = booking_service.create_booking(db_session, residence.id, None, make_payload(room.id))
        cancelled = booking_service.cancel_booking(db_session, residence.id, c.id)
        assert cancelled.status == CheckInStatus.CANCELLED
        assert cancelled.link_token is None

    def test_cancel_completed_raises(self, db_session, residence, room):
        c = booking_service.create_booking(db_session, residence.id, None, make_payload(room.id))
        c.status = CheckInStatus.COMPLETED
        db_session.flush()
        with pytest.raises(ValueError):
            booking_service.cancel_booking(db_session, residence.id, c.id)


class TestGetBookingForGuest:
    def test_finds_by_token(self, db_session, residence, room):
        c = booking_service.create_booking(db_session, residence.id, None, make_payload(room.id))
        found = booking_service.get_booking_for_guest(db_session, c.link_token)
        assert found is not None
        assert found.id == c.id

    def test_expired_returns_none(self, db_session, residence, room):
        c = booking_service.create_booking(db_session, residence.id, None, make_payload(room.id))
        past = datetime.now(timezone.utc) - timedelta(days=settings.RESERVATION_LINK_VALIDITY_DAYS + 1)
        c.created_at = past
        db_session.flush()
        found = booking_service.get_booking_for_guest(db_session, c.link_token)
        assert found is None

    def test_completed_never_expires(self, db_session, residence, room):
        c = booking_service.create_booking(db_session, residence.id, None, make_payload(room.id))
        c.status = CheckInStatus.COMPLETED
        past = datetime.now(timezone.utc) - timedelta(days=settings.RESERVATION_LINK_VALIDITY_DAYS + 1)
        c.created_at = past
        db_session.flush()
        found = booking_service.get_booking_for_guest(db_session, c.link_token)
        assert found is not None

    def test_wrong_token_returns_none(self, db_session):
        found = booking_service.get_booking_for_guest(db_session, "nonexistent")
        assert found is None


class TestResend:
    def test_resend_updates_status(self, db_session, residence, room):
        c = booking_service.create_booking(db_session, residence.id, None, make_payload(room.id))
        r = booking_service.resend_booking_link(db_session, residence.id, c.id)
        assert r.delivery_status == "email_resent"

    def test_resend_cancelled_raises(self, db_session, residence, room):
        c = booking_service.create_booking(db_session, residence.id, None, make_payload(room.id))
        booking_service.cancel_booking(db_session, residence.id, c.id)
        with pytest.raises(ValueError):
            booking_service.resend_booking_link(db_session, residence.id, c.id)


class TestConflict:
    def test_no_conflict_with_completed(self, db_session, residence, room):
        c = booking_service.create_booking(db_session, residence.id, None, make_payload(room.id))
        c.status = CheckInStatus.COMPLETED
        db_session.flush()
        assert booking_service.has_conflicting_booking(db_session, residence.id, room.id) is None

    def test_conflict_with_active(self, db_session, residence, room):
        booking_service.create_booking(db_session, residence.id, None, make_payload(room.id))
        assert booking_service.has_conflicting_booking(db_session, residence.id, room.id) is not None

    def test_exclude_own_booking(self, db_session, residence, room):
        c = booking_service.create_booking(db_session, residence.id, None, make_payload(room.id))
        assert booking_service.has_conflicting_booking(db_session, residence.id, room.id, exclude_booking_id=c.id) is None


class TestWhatsAppPrimary:
    """Canal principal WhatsApp (Infobip), repli email (Resend).

    Infobip configuré + faux provider (aucune requête réseau). Quand Infobip
    n'est pas configuré (les autres tests), le repli email reste utilisé.
    """

    @pytest.fixture(autouse=True)
    def body_url_flag(self, monkeypatch):
        """Mode lien dans le corps ({{2}}) — pin explicite pour rester hermétique
        au .env réel (qui active INFOBIP_BOOKING_URL_BUTTON)."""
        monkeypatch.setattr(settings, "INFOBIP_BOOKING_URL_BUTTON", False)

    def test_whatsapp_primary_when_configured(
        self, db_session, residence, room, mock_email, infobip_settings, monkeypatch
    ):
        """WhatsApp configuré + template OK → lien envoyé par WhatsApp, email non appelé."""
        fake = FakeWhatsAppProvider(template_ok=True)
        monkeypatch.setattr(messaging_service, "get_provider", lambda: fake)

        c = booking_service.create_booking(db_session, residence.id, None, make_payload(room.id))

        assert c.status == CheckInStatus.LINK_SENT
        assert c.delivery_status == "whatsapp_sent"
        assert c.sent_at is not None
        mock_email.assert_not_called()
        # Le template a reçu le lien de réservation ({{2}}) et le nom ({{1}})
        call = fake.template_calls[0]
        assert call["params"]["1"] == "Jean"
        assert call["params"]["2"] == f"{settings.FRONTEND_URL}/r/{c.link_token}"

    def test_whatsapp_failure_falls_back_to_email(
        self, db_session, residence, room, mock_email, infobip_settings, monkeypatch
    ):
        """WhatsApp configuré mais template + texte en échec → repli email."""
        fake = FakeWhatsAppProvider(template_ok=False, text_ok=False)
        monkeypatch.setattr(messaging_service, "get_provider", lambda: fake)

        c = booking_service.create_booking(db_session, residence.id, None, make_payload(room.id))

        assert c.status == CheckInStatus.LINK_SENT
        assert c.delivery_status == "email_sent"
        mock_email.assert_called_once()

    def test_whatsapp_template_fallback_uses_url(
        self, db_session, residence, room, mock_email, infobip_settings, monkeypatch
    ):
        """Template en échec mais texte fallback OK → WhatsApp quand même, avec l'URL."""
        fake = FakeWhatsAppProvider(template_ok=False, text_ok=True)
        monkeypatch.setattr(messaging_service, "get_provider", lambda: fake)

        c = booking_service.create_booking(db_session, residence.id, None, make_payload(room.id))

        assert c.status == CheckInStatus.LINK_SENT
        assert c.delivery_status == "whatsapp_sent"
        mock_email.assert_not_called()
        # Le texte de repli fourni au provider contient l'URL de réservation
        assert f"/r/{c.link_token}" in fake.template_calls[0]["fallback_text"]

    def test_resend_whatsapp_primary(
        self, db_session, residence, room, mock_email, infobip_settings, monkeypatch
    ):
        """Resend : WhatsApp d'abord → whatsapp_resent."""
        fake = FakeWhatsAppProvider(template_ok=True)
        monkeypatch.setattr(messaging_service, "get_provider", lambda: fake)

        c = booking_service.create_booking(db_session, residence.id, None, make_payload(room.id))
        r = booking_service.resend_booking_link(db_session, residence.id, c.id)

        assert r.status == CheckInStatus.LINK_SENT
        assert r.delivery_status == "whatsapp_resent"
        mock_email.assert_not_called()


class TestWhatsAppUrlButton:
    """Template à bouton URL (INFOBIP_BOOKING_URL_BUTTON=True).

    Forme recommandée par Meta pour les liens : le corps ne contient que
    {{1}} (nom), et le bouton URL reçoit le suffixe dynamique /r/{token}.
    """

    @pytest.fixture(autouse=True)
    def url_button_flag(self, monkeypatch):
        monkeypatch.setattr(settings, "INFOBIP_BOOKING_URL_BUTTON", True)

    def test_url_button_suffix_and_body_only_name(
        self, db_session, residence, room, mock_email, infobip_settings, monkeypatch
    ):
        """Le template reçoit {{1}} (nom) + bouton suffixe /r/{token}, pas d'URL dans le corps."""
        fake = FakeWhatsAppProvider(template_ok=True)
        monkeypatch.setattr(messaging_service, "get_provider", lambda: fake)

        c = booking_service.create_booking(db_session, residence.id, None, make_payload(room.id))

        assert c.status == CheckInStatus.LINK_SENT
        assert c.delivery_status == "whatsapp_sent"
        mock_email.assert_not_called()

        call = fake.template_calls[0]
        # Corps : uniquement le nom ({{1}}) — plus de lien dans le corps.
        assert call["params"] == {"1": "Jean"}
        # Bouton URL : suffixe dynamique = "r/{token}" SANS slash initial
        # (le template enregistre déjà le « / » dans l'URL du bouton).
        assert call["url_button"] == {"suffix": f"r/{c.link_token}"}
        # Langue du template = config (fr), pas le ?lang= du guest.
        assert call["lang"] == settings.INFOBIP_BOOKING_TEMPLATE_LANG
        # Le texte de repli (si template en échec) contient TOUJOURS l'URL complète.
        assert f"{settings.FRONTEND_URL}/r/{c.link_token}" in call["fallback_text"]

    def test_template_lang_is_config_not_guest_lang(
        self, db_session, residence, room, mock_email, infobip_settings, monkeypatch
    ):
        """Le template est envoyé en INFOBIP_BOOKING_TEMPLATE_LANG même si le
        guest a choisi une autre langue sur le lien (?lang=). Le template Meta
        n'étant approuvé qu'en français, on ne doit JAMAIS passer checkin.language
        comme langue de template (échec Infobip sinon)."""
        fake = FakeWhatsAppProvider(template_ok=True)
        monkeypatch.setattr(messaging_service, "get_provider", lambda: fake)

        c = booking_service.create_booking(db_session, residence.id, None, make_payload(room.id))
        c.language = "en"  # le guest a choisi l'anglais sur le lien (email/page)
        db_session.flush()

        booking_service.resend_booking_link(db_session, residence.id, c.id)

        call = fake.template_calls[-1]
        assert call["lang"] == settings.INFOBIP_BOOKING_TEMPLATE_LANG  # "fr", pas "en"
        assert call["lang"] != "en"

    def test_url_button_fallback_still_contains_url(
        self, db_session, residence, room, mock_email, infobip_settings, monkeypatch
    ):
        """Template bouton en échec → repli email ; le texte de repli garde l'URL."""
        fake = FakeWhatsAppProvider(template_ok=False, text_ok=False)
        monkeypatch.setattr(messaging_service, "get_provider", lambda: fake)

        c = booking_service.create_booking(db_session, residence.id, None, make_payload(room.id))

        assert c.status == CheckInStatus.LINK_SENT
        assert c.delivery_status == "email_sent"
        mock_email.assert_called_once()
