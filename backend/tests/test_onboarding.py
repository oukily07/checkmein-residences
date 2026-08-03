"""Tests de l'onboarding hôte (méthode 1 : email d'invitation).

Vérifie que ``scripts.onboard_residence.onboard_residence`` :
  - crée bien le profil staff ``admin`` rattaché à la résidence AVEC les
    colonnes NOT NULL (``email``, ``hashed_password`` — migration 0006)
    renseignées — sans quoi l'insertion échoue en IntegrityError sur une
    base neuve (prod) quand le trigger auth.users n'a pas pré-créé la ligne ;
  - réutilise une résidence existante par nom (cas démo Salamanca) sans la
    dupliquer, et sait cibler une résidence par ``--residence-id``.

Mocke l'API Supabase Auth (l'email n'est jamais réellement envoyé).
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
from sqlalchemy.orm import Session

from app.db.base import Base
from app.models.residence import Residence
from app.models.staff_profile import StaffProfile, StaffRole

from scripts.onboard_residence import onboard_residence


# ── Fake Supabase Auth (le vrai client exigerait une connexion réseau) ──

class _FakeUser:
    def __init__(self, user_id: str):
        self.id = user_id  # auth.users.id tel que renvoyé par l'API


class _FakeAuthAdmin:
    def __init__(self):
        self.invited_emails: list[str] = []

    def invite_user_by_email(self, email: str, _options=None):
        self.invited_emails.append(email)
        return type("InviteResult", (), {"user": _FakeUser(str(uuid.uuid4()))})()


class _FakeSupabase:
    def __init__(self):
        self.auth = type("Auth", (), {"admin": _FakeAuthAdmin()})()


@pytest.fixture(scope="module")
def engine():
    """SQLite in-memory avec seulement les tables nécessaires à l'onboarding."""
    e = create_engine("sqlite:///:memory:", echo=False)

    @event.listens_for(e, "connect")
    def _set_sqlite_pragma(dbapi_connection, connection_record):
        cursor = dbapi_connection.cursor()
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.close()

    needed = {"residences", "users"}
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


@pytest.fixture(autouse=True)
def fake_supabase():
    fake = _FakeSupabase()
    with patch("scripts.onboard_residence.get_supabase_admin", return_value=fake):
        yield fake


def _profile_for(db_session, user_id) -> StaffProfile:
    return db_session.query(StaffProfile).filter(StaffProfile.id == user_id).first()


class TestOnboardResidence:
    def test_creates_admin_profile_with_not_null_fields(self, db_session, fake_supabase):
        """L'invitation crée un profil admin complet — email et hashed_password
        (NOT NULL en 0006) doivent être renseignés, sinon IntegrityError
        quand le trigger auth.users n'a pas pré-créé la ligne."""
        result = onboard_residence(db_session, "Résidences Salamanca", "host@example.com", "Host Name")

        assert result["residence_name"] == "Résidences Salamanca"
        assert fake_supabase.auth.admin.invited_emails == ["host@example.com"]

        prof = _profile_for(db_session, uuid.UUID(result["admin_user_id"]))
        assert prof is not None
        assert prof.email == "host@example.com"
        assert prof.hashed_password == "supabase-auth"  # Supabase Auth détient le vrai hash
        assert prof.role == StaffRole.ADMIN
        assert prof.residence_id == uuid.UUID(result["residence_id"])

        residences = db_session.query(Residence).all()
        assert len(residences) == 1
        assert residences[0].name == "Résidences Salamanca"

    def test_reuses_existing_residence_by_name(self, db_session):
        """Résidence déjà en base (cas démo Salamanca) → réutilisée, pas de doublon."""
        db_session.add(Residence(name="Résidences Salamanca", is_active=True))
        db_session.flush()

        result = onboard_residence(db_session, "Résidences Salamanca", "host@example.com", "Host Name")

        assert db_session.query(Residence).count() == 1  # pas de doublon
        existing = db_session.query(Residence).one()
        assert result["residence_id"] == str(existing.id)
        prof = _profile_for(db_session, uuid.UUID(result["admin_user_id"]))
        assert prof.residence_id == existing.id

    def test_explicit_residence_id_targets_existing(self, db_session):
        """``--residence-id`` rattache l'admin à LA résidence visée, sans
        chercher/créer par nom."""
        r = Residence(name="Autre", is_active=True)
        db_session.add(r)
        db_session.flush()

        result = onboard_residence(db_session, "Ignoré", "host@example.com", "Host Name", residence_id=str(r.id))

        assert result["residence_id"] == str(r.id)
        assert db_session.query(Residence).count() == 1  # aucune résidence créée
        prof = _profile_for(db_session, uuid.UUID(result["admin_user_id"]))
        assert prof.residence_id == r.id

    def test_missing_residence_id_raises(self, db_session):
        """UUID inexistant → ValueError propre, aucune résidence créée."""
        with pytest.raises(ValueError):
            onboard_residence(db_session, "x", "host@example.com", "Host", residence_id=str(uuid.uuid4()))
        assert db_session.query(Residence).count() == 0

    def test_invited_admin_can_login_profile(self, db_session):
        """Après onboarding, le profil est actif et rattaché — c'est ce que
        ``get_current_user`` vérifie au login (role admin + residence_id)."""
        result = onboard_residence(db_session, "Résidences Salamanca", "host@example.com", "Host Name")
        prof = _profile_for(db_session, uuid.UUID(result["admin_user_id"]))
        assert prof.is_active is True
        assert prof.role == StaffRole.ADMIN
        assert prof.residence_id is not None
