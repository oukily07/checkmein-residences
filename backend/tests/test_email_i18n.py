"""Tests de l'i18n des emails et de la capture de la langue guest.

Vérifie :
1. EMAIL_I18N est complet (toutes les clés dans les 5 langues).
2. _tr() / _html_lang_attrs() retombent correctement sur le français.
3. Chaque builder d'email rend la langue demandée (aucune fuite de
   français dans les langues non-fr) et le RTL pour l'arabe.
4. resolve_booking_link mémorise la langue choisie (`?lang=`) sur le
   CheckIn, ignore les langues inconnues, et garde le code masqué
   tant que l'identité n'est pas vérifiée.
5. Le lang est transmis aux appels email_service depuis booking_service.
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
from unittest.mock import patch

import pytest
from sqlalchemy import create_engine, event
from sqlalchemy.orm import Session

from app.db.base import Base
from app.models.checkin import CheckIn, CheckInStatus
from app.models.guest import Guest
from app.models.room import Room
from app.models.residence import Residence
from app.services import email_service
from app.api.v1.endpoints.qr import resolve_booking_link
from app.services.email_service import (
    EMAIL_LANGS,
    EMAIL_I18N,
    DEFAULT_LANG,
    _tr,
    _html_lang_attrs,
    _build_html_email,
    _build_reminder_html,
    _build_confirmation_html,
)


def make_request(lang: str | None = None) -> "Request":
    """Minimal starlette Request for calling the rate-limited endpoint
    directly (the ``@limiter.limit`` decorator validates that ``request`` is a
    genuine ``starlette.requests.Request`` with a resolvable client IP)."""
    from starlette.requests import Request

    qs = f"lang={lang}".encode() if lang else b""
    scope = {
        "type": "http",
        "method": "GET",
        "headers": [],
        "client": ("127.0.0.1", 0),
        "query_string": qs,
        "path": "/r/x/booking",
        "root_path": "",
        "scheme": "http",
        "server": ("test", 80),
    }

    async def receive():  # type: ignore[no-untyped-def]
        return {"type": "http.request", "body": b"", "more_body": False}

    return Request(scope, receive)


@pytest.fixture(scope="module")
def engine():
    """SQLite in-memory avec seulement les tables nécessaires (JSONB ignoré)."""
    e = create_engine("sqlite:///:memory:", echo=False)

    @event.listens_for(e, "connect")
    def _set_pragma(dbapi_connection, connection_record):
        cursor = dbapi_connection.cursor()
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.close()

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
    r = Residence(id=uuid.uuid4(), name="Salamanca Test", is_active=True)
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
        address="123 Rue Test",
        access_code_reveal_mode="on_arrival",  # le code dépend du statut
    )
    db_session.add(rm)
    db_session.flush()
    return rm


@pytest.fixture
def guest(db_session, residence):
    g = Guest(
        id=uuid.uuid4(),
        residence_id=residence.id,
        first_name="Jean",
        last_name="Dupont",
        phone="+33612345678",
    )
    db_session.add(g)
    db_session.flush()
    return g


def make_checkin(db_session, residence, room, guest, **kw):
    c = CheckIn(
        id=uuid.uuid4(),
        residence_id=residence.id,
        room_id=room.id,
        guest_id=guest.id,
        status=kw.pop("status", CheckInStatus.LINK_SENT),
        number_of_guests=1,
        access_code=kw.pop("access_code", "1234#5678"),
        guest_phone=kw.pop("guest_phone", "+33612345678"),
        link_token=kw.pop("link_token", "tok-" + uuid.uuid4().hex),
    )
    db_session.add(c)
    db_session.flush()
    return c


# ===========================================================================
# 1. Complétude et helpers
# ===========================================================================


class TestEmailI18nDict:
    def test_all_keys_translated_in_all_langs(self):
        """Chaque clé de EMAIL_I18N doit exister dans les 5 langues."""
        for key, translations in EMAIL_I18N.items():
            assert set(translations.keys()) == set(EMAIL_LANGS), f"clé '{key}' incomplète"

    def test_emails_langs_contains_default(self):
        assert DEFAULT_LANG in EMAIL_LANGS

    def test_tr_returns_localized_value(self):
        assert _tr("en", "greeting", name="Jean") == "Hello Jean!"
        assert _tr("de", "booking_cta") == "Zugang zu meiner Unterkunft"

    def test_tr_falls_back_to_french(self):
        """Langue inconnue ou None → français (langue par défaut du brief)."""
        assert _tr("xx", "greeting", name="Jean") == "Bonjour Jean !"
        assert _tr(None, "greeting", name="Jean") == "Bonjour Jean !"

    def test_tr_missing_key_falls_back_to_french(self):
        """Clé inconnue → KeyError volontaire (le bug doit être visible)."""
        with pytest.raises(KeyError):
            _tr("en", "key_that_does_not_exist")

    def test_html_lang_attrs(self):
        assert _html_lang_attrs("ar") == 'lang="ar" dir="rtl"'
        assert _html_lang_attrs("en") == 'lang="en"'
        assert _html_lang_attrs("fr") == 'lang="fr"'
        assert _html_lang_attrs(None) == 'lang="fr"'
        assert _html_lang_attrs("xx") == 'lang="fr"'


# ===========================================================================
# 2. Builders : rendu localisé, zéro fuite de français, RTL arabe
# ===========================================================================

# Texte distinctif par langue pour chaque template (extrait du dict).
_BOOKING_MARKERS = {
    "fr": ("Bonjour", "Accéder à mon logement", "Votre code d'accès"),
    "en": ("Hello", "Access my accommodation", "Your access code"),
    "es": ("Hola", "Acceder a mi alojamiento", "Su código de acceso"),
    "de": ("Hallo", "Zugang zu meiner Unterkunft", "Ihr Zugangscode"),
    "ar": ("مرحبًا", "الوصول إلى مكان إقامتي", "رمز الوصول الخاص بك"),
}

_REMINDER_MARKERS = {
    "fr": ("Bonjour", "votre check-out pour", "Heure limite de départ"),
    "en": ("Hello", "your check-out for", "Departure time limit"),
    "es": ("Hola", "su check-out para", "Hora límite de salida"),
    "de": ("Hallo", "Ihr Check-out für", "Späteste Abreisezeit"),
    "ar": ("مرحبًا", "موعد خروجك من", "آخر موعد للمغادرة"),
}

_CONFIRMATION_MARKERS = {
    "fr": ("Bonjour", "Votre check-in est terminé", "Arrivée"),
    "en": ("Hello", "Your check-in is complete", "Check-in"),
    "es": ("Hola", "Su check-in ha finalizado", "Llegada"),
    "de": ("Hallo", "Ihr Check-in ist abgeschlossen", "Ankunft"),
    "ar": ("مرحبًا", "اكتمل تسجيل وصولك", "الوصول"),
}

FRENCH_LEAKS = ("Bonjour", "Accéder", "Votre", "votre check-out", "check-in est terminé", "Heure limite")


def _assert_localized(html: str, lang: str, markers):
    if lang == "ar":
        assert 'dir="rtl"' in html
        assert 'lang="ar"' in html
    else:
        assert 'dir="rtl"' not in html
    for marker in markers:
        assert marker in html, f"marqueur '{marker}' absent pour {lang}"
    if lang != "fr":
        for leak in FRENCH_LEAKS:
            assert leak not in html, f"fuite française '{leak}' dans l'email {lang}"


@pytest.mark.parametrize("lang", EMAIL_LANGS)
def test_build_html_email_localized(lang):
    html = _build_html_email(
        greeting=_tr(lang, "greeting", name="Jean"),
        residence_name="Salamanca Test",
        booking_url="https://example.com/r/abc",
        access_code="1234#5678",
        lang=lang,
    )
    _assert_localized(html, lang, _BOOKING_MARKERS[lang])


@pytest.mark.parametrize("lang", EMAIL_LANGS)
def test_build_reminder_html_localized(lang):
    html = _build_reminder_html(
        greeting=_tr(lang, "greeting", name="Jean"),
        residence_name="Salamanca Test",
        checkout_time="11:00",
        room_number="101",
        parking_info="Place 42",
        lang=lang,
    )
    _assert_localized(html, lang, _REMINDER_MARKERS[lang])


@pytest.mark.parametrize("lang", EMAIL_LANGS)
def test_build_confirmation_html_localized(lang):
    html = _build_confirmation_html(
        greeting=_tr(lang, "greeting", name="Jean"),
        residence_name="Salamanca Test",
        room_number="101",
        access_code="1234#5678",
        checkin_time="15:00",
        checkout_time="11:00",
        address="123 Rue Test",
        google_maps_url="https://maps.google.com/?q=test",
        parking_info="Place 42",
        wifi_name="TestWiFi",
        wifi_password="test123",
        house_rules="No smoking",
        arrival_instructions="Ring the bell",
        residence_guide="Guide PDF",
        reception_phone="+212600000000",
        emergency_contact="+212699999999",
        lang=lang,
    )
    _assert_localized(html, lang, _CONFIRMATION_MARKERS[lang])


# ===========================================================================
# 3. Fonctions d'envoi : sujet + html localisés (Resend mocké)
# ===========================================================================


@patch("app.services.email_service._send_via_resend")
def test_send_booking_link_email_localized(mock_send):
    mock_send.return_value = {"message_id": "m"}
    email_service.send_booking_link_email(
        "guest@example.com",
        "https://example.com/r/abc",
        guest_name="Jean",
        residence_name="Salamanca Test",
        lang="de",
    )
    _, subject, html = mock_send.call_args.args
    assert "Zugangslink" in subject
    assert 'lang="de"' in html
    assert "Bonjour" not in html
    assert "Zugang zu meiner Unterkunft" in html


@patch("app.services.email_service._send_via_resend")
def test_send_booking_link_email_rtl_arabic(mock_send):
    mock_send.return_value = {"message_id": "m"}
    email_service.send_booking_link_email(
        "guest@example.com",
        "https://example.com/r/abc",
        guest_name="Jean",
        lang="ar",
    )
    _, subject, html = mock_send.call_args.args
    assert "رابط الوصول" in subject
    assert 'lang="ar"' in html
    assert 'dir="rtl"' in html
    assert "Bonjour" not in html


# ===========================================================================
# 4. Capture de la langue sur resolve_booking_link
# ===========================================================================


class TestResolveBookingLinkLanguage:
    def test_captures_lang_and_marks_opened(self, db_session, residence, room, guest):
        c = make_checkin(db_session, residence, room, guest)
        resolve_booking_link(request=make_request("es"), code=c.link_token, lang="es", db=db_session)
        db_session.refresh(c)
        assert c.language == "es"
        assert c.status == CheckInStatus.LINK_OPENED

    def test_ignores_unknown_lang(self, db_session, residence, room, guest):
        c = make_checkin(db_session, residence, room, guest)
        resolve_booking_link(request=make_request("xx"), code=c.link_token, lang="xx", db=db_session)
        db_session.refresh(c)
        assert c.language is None

    def test_lang_overwrites_previous_choice(self, db_session, residence, room, guest):
        c = make_checkin(db_session, residence, room, guest)
        c.language = "es"
        db_session.flush()
        resolve_booking_link(request=make_request("de"), code=c.link_token, lang="de", db=db_session)
        db_session.refresh(c)
        assert c.language == "de"

    def test_no_lang_keeps_existing(self, db_session, residence, room, guest):
        c = make_checkin(db_session, residence, room, guest)
        c.language = "fr"
        db_session.flush()
        resolve_booking_link(request=make_request(), code=c.link_token, db=db_session)
        db_session.refresh(c)
        assert c.language == "fr"

    def test_access_code_hidden_until_verified(self, db_session, residence, room, guest):
        c = make_checkin(db_session, residence, room, guest)
        result = resolve_booking_link(request=make_request(), code=c.link_token, db=db_session)
        assert result.access_code is None
        assert result.address is None

        # Après vérification d'identité, le code est révélé
        c.status = CheckInStatus.IDENTITY_VERIFIED
        db_session.flush()
        result = resolve_booking_link(request=make_request(), code=c.link_token, db=db_session)
        assert result.access_code == c.access_code
        assert result.address == room.address


# ===========================================================================
# 5. Wiring : booking_service transmet lang aux appels email_service
# ===========================================================================


@patch("app.services.booking_service.email_service.send_booking_link_email")
def test_resend_forwards_guest_language(mock_send, db_session, residence, room):
    from app.schemas.checkin import BookingCreateInput
    from app.services import booking_service

    mock_send.return_value = {"message_id": "m"}
    c = booking_service.create_booking(
        db_session, residence.id, None,
        BookingCreateInput(
            room_id=room.id,
            access_code="1234#5678",
            guest_name="Jean Dupont",
            guest_phone="+33612345678",
            guest_email="jean@example.com",
            number_of_guests=1,
        ),
    )
    c.language = "es"
    db_session.flush()

    booking_service.resend_booking_link(db_session, residence.id, c.id)
    kwargs = mock_send.call_args.kwargs
    assert kwargs.get("lang") == "es"
    # L'appel de création (avant choix de langue) utilisait lang=None
    assert mock_send.call_count == 2
