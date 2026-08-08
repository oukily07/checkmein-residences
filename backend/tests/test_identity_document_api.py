"""Tests d'intégration — consultation de la pièce d'identité du guest.

Vérifie le scénario client « l'admin veut voir la carte nationale du
guest » : l'endpoint ``GET /api/v1/checkins/{checkin_id}/identity/document-url``
renvoie des URLs signées (front + back) pour la pièce d'identité scannée,
et seulement aux membres de la résidence concernée.

Utilise SQLite en mémoire (comme test_room_config_api) et override l'authent
Supabase (get_current_user) pour tester sans JWT réel. Le storage Supabase
(S3) est mocké : on ne veut pas d'appel réseau dans les tests.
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
from collections.abc import Generator

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.ext.compiler import compiles
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool


# SQLite ne sait pas compiler JSONB (Postgres-only). Pour la durée des tests,
# on lui fait émettre un simple "JSON" — la sérialisation du type est conservée.
@compiles(JSONB, "sqlite")
def _compile_jsonb_for_sqlite(type_, compiler, **kw):
    return "JSON"

from app.api.deps import get_current_user, get_db
from app.db.base import Base
from app.main import app
from app.models.residence import Residence
from app.models.room import Room
from app.models.staff_profile import StaffProfile, StaffRole
from app.schemas.auth import CurrentUser
from app.services import storage_service


@pytest.fixture(scope="module")
def engine():
    """SQLite in-memory, single connection pool, FK enforcement.

    Tables créées : residences, rooms, users, guests, check_ins et
    identity_documents (la colonne JSONB de identity_documents est compilée
    en JSON pour SQLite par le décorateur ci-dessus).
    """
    e = create_engine(
        "sqlite:///:memory:",
        echo=False,
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )

    @event.listens_for(e, "connect")
    def _set_sqlite_pragma(dbapi_connection, connection_record):
        cursor = dbapi_connection.cursor()
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.close()

    needed = {"residences", "rooms", "users", "guests", "check_ins", "identity_documents"}
    for name, table in Base.metadata.tables.items():
        if name in needed:
            table.create(bind=e)

    yield e
    Base.metadata.drop_all(bind=e)


@pytest.fixture(scope="module")
def client(engine) -> Generator[TestClient, None, None]:
    TestingSessionLocal = sessionmaker(bind=engine, expire_on_commit=False)

    def override_get_db():
        db = TestingSessionLocal()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_db] = override_get_db
    with TestClient(app) as c:
        yield c
    app.dependency_overrides.clear()


@pytest.fixture(scope="module")
def seeded(engine):
    """Résidence A + B et leurs admins/staff persistés pour tout le module."""
    db = Session(bind=engine, expire_on_commit=False)
    res_a = Residence(id=uuid.uuid4(), name="Salamanca A Test", is_active=True)
    res_b = Residence(id=uuid.uuid4(), name="Salamanca B Test", is_active=True)
    admin = StaffProfile(
        id=uuid.uuid4(),
        email="admin@salamanca.test",
        full_name="Admin Salamanca",
        residence_id=res_a.id,
        role=StaffRole.ADMIN,
        is_active=True,
        hashed_password="test-hash",
    )
    staff = StaffProfile(
        id=uuid.uuid4(),
        email="staff@salamanca.test",
        full_name="Staff Salamanca",
        residence_id=res_a.id,
        role=StaffRole.STAFF,
        is_active=True,
        hashed_password="test-hash",
    )
    admin_b = StaffProfile(
        id=uuid.uuid4(),
        email="admin-b@salamanca.test",
        full_name="Admin Salamanca 2",
        residence_id=res_b.id,
        role=StaffRole.ADMIN,
        is_active=True,
        hashed_password="test-hash",
    )
    db.add_all([res_a, res_b, admin, staff, admin_b])
    db.commit()
    db.close()  # libère la connexion partagée avant les tests
    yield {"res_a": res_a, "res_b": res_b, "admin": admin, "staff": staff, "admin_b": admin_b}


@pytest.fixture
def booking_with_doc(engine, seeded):
    """Un guest + une réservation active sur A, avec une CNI scannée (front + back).

    Insertion directe en DB : on teste ici la LECTURE de la pièce, pas la
    création du guest/checkin (couverts par les tests booking/checkin)."""
    from app.models.checkin import CheckIn, CheckInStatus
    from app.models.guest import Guest
    from app.models.identity_document import DocumentType, IdentityDocument

    # Valeurs UNIQUE (numéro d'appartement, téléphone) rendues uniques par
    # invocation : le fixture est function-scoped sur un engine module-scoped.
    suffix = uuid.uuid4().hex[:6]
    db = Session(bind=engine, expire_on_commit=False)
    room = Room(
        id=uuid.uuid4(),
        residence_id=seeded["res_a"].id,
        room_number=f"A-{suffix}",
        requires_identity_scan=True,
    )
    guest = Guest(
        id=uuid.uuid4(),
        residence_id=seeded["res_a"].id,
        first_name="Karim",
        last_name="Bennani",
        phone=f"+21266{suffix}",
    )
    db.add_all([room, guest])
    db.flush()
    checkin = CheckIn(
        id=uuid.uuid4(),
        residence_id=seeded["res_a"].id,
        room_id=room.id,
        guest_id=guest.id,
        access_code="1234#5678",
        guest_phone=f"+21266{suffix}",
        status=CheckInStatus.LINK_SENT,
        number_of_guests=1,
    )
    db.add(checkin)
    db.flush()
    doc_front = IdentityDocument(
        id=uuid.uuid4(),
        residence_id=seeded["res_a"].id,
        check_in_id=checkin.id,
        document_type=DocumentType.NATIONAL_ID,
        image_path="cni/karim-bennani/front.jpg",
        side="front",
        is_confirmed_by_guest=True,
    )
    doc_back = IdentityDocument(
        id=uuid.uuid4(),
        residence_id=seeded["res_a"].id,
        check_in_id=checkin.id,
        document_type=DocumentType.NATIONAL_ID,
        image_path="cni/karim-bennani/back.jpg",
        side="back",
        is_confirmed_by_guest=True,
    )
    db.add_all([doc_front, doc_back])
    db.commit()
    db.close()
    yield {
        "checkin_id": checkin.id,
        "room": room,
        "guest": guest,
        "doc_front": doc_front,
        "doc_back": doc_back,
    }


def _set_auth(user: StaffProfile) -> None:
    """Override l'auth Supabase avec un utilisateur de test (admin ou staff)."""

    def _fake_user():
        return CurrentUser(
            id=user.id,
            email=user.email,
            role=user.role,
            residence_id=user.residence_id,
        )

    app.dependency_overrides[get_current_user] = _fake_user


def _clear_auth() -> None:
    app.dependency_overrides.pop(get_current_user, None)


class TestViewIdentityDocument:
    """GET /api/v1/checkins/{id}/identity/document-url — voir la CNI du guest."""

    @pytest.fixture(autouse=True)
    def _mock_storage(self, monkeypatch):
        """Le storage Supabase est simulé : l'URL signée est factice, aucun
        appel réseau n'est émis par le test."""
        monkeypatch.setattr(
            storage_service,
            "get_signed_url",
            lambda bucket, path, expires_in=storage_service.SIGNED_URL_EXPIRY_SECONDS: (
                f"https://fake.signed/{bucket}/{path}?token=abc"
            ),
        )

    def _get(self, client, checkin_id: str, as_user=None):
        if as_user is not None:
            _set_auth(as_user)
        else:
            _clear_auth()
        return client.get(f"/api/v1/checkins/{checkin_id}/identity/document-url")

    def test_admin_gets_signed_urls_front_and_back(self, client, seeded, booking_with_doc):
        """L'admin de la résidence voit la CNI du guest : URLs signées pour le
        recto (front) et le verso (back), expirant dans 1 heure."""
        resp = self._get(client, booking_with_doc["checkin_id"], as_user=seeded["admin"])
        assert resp.status_code == 200, resp.text
        body = resp.json()

        front = body.get("front")
        back = body.get("back")
        assert front is not None, "URL signée 'front' absente"
        assert back is not None, "URL signée 'back' absente"
        assert front["url"].endswith("front.jpg?token=abc")
        assert back["url"].endswith("back.jpg?token=abc")
        assert front["expires_in_seconds"] == storage_service.SIGNED_URL_EXPIRY_SECONDS
        assert back["expires_in_seconds"] == storage_service.SIGNED_URL_EXPIRY_SECONDS

    def test_staff_can_view_identity(self, client, seeded, booking_with_doc):
        """Le staff (lecture seule) peut aussi consulter la pièce d'identité
        — c'est une lecture, pas une modification."""
        resp = self._get(client, booking_with_doc["checkin_id"], as_user=seeded["staff"])
        assert resp.status_code == 200, resp.text
        assert "front" in resp.json()

    def test_unauthenticated_401(self, client, seeded, booking_with_doc):
        """Pas de token → 401."""
        resp = self._get(client, booking_with_doc["checkin_id"])
        assert resp.status_code == 401

    def test_admin_other_residence_cannot_view_404(self, client, seeded, booking_with_doc):
        """L'admin d'une AUTRE résidence ne peut pas voir la CNI → 404
        (pas de fuite : la pièce est hors de sa résidence)."""
        resp = self._get(client, booking_with_doc["checkin_id"], as_user=seeded["admin_b"])
        assert resp.status_code == 404

    def test_unknown_checkin_404(self, client, seeded):
        """Réservation inexistante → 404."""
        resp = self._get(client, str(uuid.uuid4()), as_user=seeded["admin"])
        assert resp.status_code == 404
