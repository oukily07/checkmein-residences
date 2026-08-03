"""Tests d'intégration — API de configuration des appartements (rooms).

Vérifie le scénario client Salamanca « configuration à la première fois » :
l'admin saisit une fois toutes les infos fixes d'un appartement (WiFi,
adresse, parking, règles, heures check-in/out, bâtiment, scan ID…) et elles
sont réellement persistées, listées et modifiables — avec les garde-fous
(interdiction de doublon, permissions admin, isolation par résidence).

Utilise SQLite en mémoire (comme conftest_booking) et override l'authent
Supabase (get_current_user) pour tester les endpoints sans JWT réel.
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
from app.models.staff_profile import StaffProfile, StaffRole
from app.schemas.auth import CurrentUser


@pytest.fixture(scope="module")
def engine():
    """SQLite in-memory, single connection pool, FK enforcement.

    On crée seulement les tables nécessaires aux tests (résidences, rooms,
    users, guests, check_ins) : `Base.metadata.create_all` échoue en SQLite
    à cause de la colonne JSONB de `identity_documents` (Postgres-only).
    `check_ins` est requis car `list_rooms` calcule `is_occupied` en
    interrogeant les réservations actives.
    """
    # StaticPool : une seule connexion partagée entre TOUS les threads.
    # Sans ça, SQLite :memory: crée une base vide par connexion, et les
    # endpoints sync (exécutés par TestClient dans des threads) verraient
    # une base sans tables. check_same_thread=False autorise ce partage.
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
    """TestClient avec une vraie session DB par requête (SQLite in-memory
    persiste car le pool ne crée qu'une connexion)."""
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
    """Résidence + admin + staff persistés pour tout le module.

    expire_on_commit=False + close() : on libère l'unique connexion StaticPool
    après le seed, sinon la session restée ouverte interfère avec les
    transactions des requêtes suivantes (FK failures en cascade)."""
    db = Session(bind=engine, expire_on_commit=False)
    res_a = Residence(id=uuid.uuid4(), name="Salamanca 1 Test", is_active=True)
    res_b = Residence(id=uuid.uuid4(), name="Salamanca 2 Test", is_active=True)
    admin = StaffProfile(
        id=uuid.uuid4(),
        email="admin@salamanca.test",
        full_name="Admin Salamanca",
        residence_id=res_a.id,
        role=StaffRole.ADMIN,
        is_active=True,
        # NOT NULL sans défaut — géré par Supabase Auth en prod, factice ici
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


def _room_number(prefix: str = "1") -> str:
    return f"{prefix}{uuid.uuid4().hex[:6]}"


FULL_CONFIG = {
    "room_number": None,  # set per test
    "floor": "3",
    "address": "Av. Mohamed V, Nador — Appt 3B",
    "google_maps_url": "https://maps.google.com/?q=35.168,-2.933",
    "parking_info": "Place P12 au sous-sol",
    "wifi_name": "Salamanca-3B",
    "wifi_password": "wifi-secret-2026",
    "house_rules": "Pas de fête, silence après 22h.",
    "arrival_instructions": "Code porte hall : #4512#",
    "residence_guide": "Guide complet du séjour (PDF)",
    "checkin_time": "15:00",
    "checkout_time": "11:00",
    "useful_contacts": "Urgences: 112 — Gardien: 0661 23 45 67",
    "building_name": "Salamanca 1",
    "requires_identity_scan": True,
    "requires_signature": False,
    "access_code_reveal_mode": "after_identity",
}


class TestCreateApartment:
    """POST /api/v1/rooms — configuration à la première fois."""

    def test_full_config_persists(self, client, seeded):
        """L'admin saisit toutes les infos d'un appartement → elles sont
        réellement sauvegardées (chaque champ fait un aller-retour)."""
        _set_auth(seeded["admin"])
        payload = {**FULL_CONFIG, "room_number": _room_number("30")}
        resp = client.post("/api/v1/rooms", json=payload)
        assert resp.status_code == 201, resp.text
        body = resp.json()
        assert body["id"]
        for field in FULL_CONFIG:
            assert body[field] == payload[field], f"champ {field} non persisté"
        assert body["is_active"] is True
        assert body["is_occupied"] is False

    def test_defaults_when_minimal(self, client, seeded):
        """Saisie minimale → scan ID + signature activés par défaut,
        mode de révélation du code 'after_identity'."""
        _set_auth(seeded["admin"])
        resp = client.post("/api/v1/rooms", json={"room_number": _room_number("31")})
        assert resp.status_code == 201, resp.text
        body = resp.json()
        assert body["requires_identity_scan"] is True
        assert body["requires_signature"] is True
        assert body["access_code_reveal_mode"] == "after_identity"
        assert body["is_active"] is True

    def test_duplicate_room_number_conflict(self, client, seeded):
        """Deux appartements avec le même numéro dans la même résidence → 409."""
        _set_auth(seeded["admin"])
        num = _room_number("32")
        assert client.post("/api/v1/rooms", json={"room_number": num}).status_code == 201
        dup = client.post("/api/v1/rooms", json={"room_number": num})
        assert dup.status_code == 409

    def test_staff_cannot_create(self, client, seeded):
        """Un staff (lecture seule) ne peut pas configurer un appartement → 403."""
        _set_auth(seeded["staff"])
        resp = client.post("/api/v1/rooms", json={"room_number": _room_number("33")})
        assert resp.status_code == 403

    def test_unauthenticated_401(self, client, seeded):
        """Pas de token → 401."""
        _clear_auth()
        resp = client.post("/api/v1/rooms", json={"room_number": _room_number("34")})
        assert resp.status_code == 401


class TestListApartments:
    """GET /api/v1/rooms"""

    def test_created_room_appears_with_config(self, client, seeded):
        _set_auth(seeded["admin"])
        payload = {**FULL_CONFIG, "room_number": _room_number("40")}
        created = client.post("/api/v1/rooms", json=payload).json()

        resp = client.get("/api/v1/rooms")
        assert resp.status_code == 200
        rooms = resp.json()
        match = [r for r in rooms if r["id"] == created["id"]]
        assert match, "appartement créé absent du listing"
        room = match[0]
        assert room["room_number"] == payload["room_number"]
        assert room["wifi_name"] == payload["wifi_name"]
        assert room["building_name"] == payload["building_name"]
        assert room["requires_identity_scan"] is True
        assert room["is_occupied"] is False

    def test_building_filter(self, client, seeded):
        _set_auth(seeded["admin"])
        num = _room_number("41")
        client.post("/api/v1/rooms", json={**FULL_CONFIG, "room_number": num, "building_name": "Salamanca 1"})
        other = client.post("/api/v1/rooms", json={**FULL_CONFIG, "room_number": _room_number("42"), "building_name": "Salamanca 2"})
        rooms = client.get("/api/v1/rooms?building=Salamanca%202").json()
        ids = [r["id"] for r in rooms]
        assert other.json()["id"] in ids
        assert num not in ids  # appartement Salamanca 1 exclu du filtre

    def test_isolation_between_residences(self, client, seeded):
        """L'admin de A ne voit pas les appartements créés par l'admin de B."""
        # Admin B crée un appartement dans SA résidence (résidence B)
        _set_auth(seeded["admin_b"])
        b_room = client.post(
            "/api/v1/rooms",
            json={**FULL_CONFIG, "room_number": _room_number("43"), "building_name": "Salamanca 2"},
        ).json()

        # Admin A liste SES appartements → celui de B est invisible
        _set_auth(seeded["admin"])
        rooms = client.get("/api/v1/rooms").json()
        assert all(r["id"] != b_room["id"] for r in rooms)


class TestUpdateApartment:
    """PATCH /api/v1/rooms/{id}"""

    def test_partial_update_keeps_other_fields(self, client, seeded):
        _set_auth(seeded["admin"])
        payload = {**FULL_CONFIG, "room_number": _room_number("50")}
        created = client.post("/api/v1/rooms", json=payload).json()
        rid = created["id"]

        # On ne modifie qu'un sous-ensemble → le reste doit rester intact
        resp = client.patch(
            f"/api/v1/rooms/{rid}",
            json={"wifi_password": "nouveau-mot-de-passe", "requires_identity_scan": False},
        )
        assert resp.status_code == 200, resp.text
        body = resp.json()
        assert body["wifi_password"] == "nouveau-mot-de-passe"
        assert body["requires_identity_scan"] is False
        assert body["wifi_name"] == payload["wifi_name"]  # non modifié
        assert body["house_rules"] == payload["house_rules"]  # non modifié
        assert body["checkin_time"] == payload["checkin_time"]

    def test_change_wifi_code_persists(self, client, seeded):
        """Scénario réel : on change le code WiFi d'un appartement existant.
        Le nouveau code est visible via l'API et l'ancien est remplacé
        (aucun doublon, aucun autre champ touché)."""
        _set_auth(seeded["admin"])
        created = client.post(
            "/api/v1/rooms",
            json={**FULL_CONFIG, "room_number": _room_number("52"), "wifi_password": "ancien-code-1234"},
        ).json()
        rid = created["id"]

        # L'hôte change le code WiFi (et le nom du réseau)
        resp = client.patch(
            f"/api/v1/rooms/{rid}",
            json={"wifi_password": "nouveau-code-9999", "wifi_name": "Salamanca-NEW"},
        )
        assert resp.status_code == 200, resp.text
        assert resp.json()["wifi_password"] == "nouveau-code-9999"
        assert resp.json()["wifi_name"] == "Salamanca-NEW"

        # Rechargement via GET : le changement est réellement persisté
        body = client.get(f"/api/v1/rooms/{rid}").json()
        assert body["wifi_password"] == "nouveau-code-9999"
        assert body["wifi_name"] == "Salamanca-NEW"
        assert body["wifi_password"] != "ancien-code-1234"  # l'ancien est remplacé

        # Le listing reflète aussi le nouveau code
        listing = client.get("/api/v1/rooms").json()
        match = [r for r in listing if r["id"] == rid]
        assert match and match[0]["wifi_password"] == "nouveau-code-9999"

        # Les autres champs de config restent intacts
        assert body["address"] == FULL_CONFIG["address"]
        assert body["house_rules"] == FULL_CONFIG["house_rules"]
        assert body["parking_info"] == FULL_CONFIG["parking_info"]

    def test_update_all_config_fields(self, client, seeded):
        """Toutes les infos d'un appartement sont modifiables — horaires
        check-in/checkout, adresse, règles, contacts, scan ID, etc.

        On crée l'appartement avec FULL_CONFIG puis on change CHAQUE champ
        éditable en une seule requête et on re-vérifie via GET que tout est
        réellement persisté (les horaires par exemple).
        """
        updated = {
            "address": "Av. Al Massira, Nador — Appt 12A",
            "google_maps_url": "https://maps.google.com/?q=35.172,-2.940",
            "parking_info": "Place G5, parking extérieur gratuit",
            "wifi_name": "Salamanca-12A",
            "wifi_password": "nouveau-code-8888",
            "house_rules": "Animaux non acceptés. Couvre-feu 23h.",
            "arrival_instructions": "Récupérer les clés chez le gardien, étage 2",
            "residence_guide": "Guide 2026 révisé (PDF)",
            "checkin_time": "14:00",   # horaire d'arrivée modifié
            "checkout_time": "12:00",  # horaire de départ modifié
            "useful_contacts": "Urgences: 112 — Technique: 0666 54 32 10",
            "building_name": "Salamanca 2",
            "requires_identity_scan": False,
            "requires_signature": True,  # était False dans FULL_CONFIG
            "access_code_reveal_mode": "immediate",
            "is_active": False,
        }
        _set_auth(seeded["admin"])
        created = client.post(
            "/api/v1/rooms",
            json={**FULL_CONFIG, "room_number": _room_number("53")},
        ).json()
        rid = created["id"]

        # Vérifier que les valeurs initiales différaient bien des nouvelles
        for field, new_val in updated.items():
            assert created.get(field) != new_val, f"{field} identique avant/après — test inutile"

        resp = client.patch(f"/api/v1/rooms/{rid}", json=updated)
        assert resp.status_code == 200, resp.text
        body = resp.json()
        for field, new_val in updated.items():
            assert body[field] == new_val, f"champ {field} non mis à jour (PATCH)"

        # Rechargement via GET : la persistance est réelle, pas un artefact
        reloaded = client.get(f"/api/v1/rooms/{rid}").json()
        for field, new_val in updated.items():
            assert reloaded[field] == new_val, f"champ {field} non persisté (GET)"

        # Le numéro d'appartement est immuable (identité de l'unité)
        assert reloaded["room_number"] == created["room_number"]

    def test_update_unknown_room_404(self, client, seeded):
        _set_auth(seeded["admin"])
        resp = client.patch(
            f"/api/v1/rooms/{uuid.uuid4()}",
            json={"wifi_name": "X"},
        )
        assert resp.status_code == 404

    def test_staff_cannot_update(self, client, seeded):
        _set_auth(seeded["admin"])
        created = client.post("/api/v1/rooms", json={"room_number": _room_number("51")}).json()
        _set_auth(seeded["staff"])
        resp = client.patch(f"/api/v1/rooms/{created['id']}", json={"wifi_name": "X"})
        assert resp.status_code == 403


class TestSearchOccupant:
    """GET /api/v1/rooms/search — recherche l'occupant par appartement
    OU par nom/téléphone, et expose ses infos + statut d'identité."""

    @staticmethod
    def _occupy_room(engine, seeded, room, first="Jean", last="Dupont", phone="+33611112222"):
        """Insère un guest + une réservation active sur l'appartement, comme
        si l'hôte l'avait créée (la pièce devient occupée)."""
        from app.models.checkin import CheckIn, CheckInStatus
        from app.models.guest import Guest

        db = Session(bind=engine)
        guest = Guest(
            id=uuid.uuid4(),
            residence_id=seeded["res_a"].id,
            first_name=first,
            last_name=last,
            phone=phone,
        )
        # flush du guest AVANT d'ajouter le checkin (le tri automatique de
        # SQLAlchemy n'ordonne pas guest→checkin sur ce schéma ; booking_service
        # fait pareil explicitement en prod)
        db.add(guest)
        db.flush()
        checkin = CheckIn(
            id=uuid.uuid4(),
            residence_id=seeded["res_a"].id,
            room_id=uuid.UUID(room["id"]),  # l'API renvoie l'id en str JSON
            guest_id=guest.id,
            access_code="1234#5678",
            guest_phone=phone,
            status=CheckInStatus.LINK_SENT,
            number_of_guests=1,
        )
        db.add(checkin)
        db.commit()
        db.close()
        return guest, checkin

    def test_search_by_room_number(self, client, seeded, engine):
        _set_auth(seeded["admin"])
        room = client.post("/api/v1/rooms", json={"room_number": _room_number("70")}).json()
        self._occupy_room(engine, seeded, room)
        results = client.get(f"/api/v1/rooms/search?q={room['room_number']}").json()
        assert any(r["room"]["id"] == room["id"] for r in results), "appartement absent des résultats"

    def test_search_by_guest_name_or_phone(self, client, seeded, engine):
        _set_auth(seeded["admin"])
        room = client.post("/api/v1/rooms", json={"room_number": _room_number("71")}).json()
        self._occupy_room(engine, seeded, room, first="Marie", last="Benzine", phone="+212661223344")

        # Par nom de famille (partiel)
        by_name = client.get("/api/v1/rooms/search?q=benzine").json()
        assert any(r["room"]["id"] == room["id"] for r in by_name), "recherche par nom de famille"

        # Par téléphone (partiel)
        by_phone = client.get("/api/v1/rooms/search?q=661223").json()
        assert any(r["room"]["id"] == room["id"] for r in by_phone), "recherche par téléphone"

        # L'occupant est exposé avec ses infos
        match = [r for r in by_name if r["room"]["id"] == room["id"]][0]
        assert match["occupant"]["first_name"] == "Marie"
        assert match["occupant"]["last_name"] == "Benzine"
        assert match["occupant"]["phone"] == "+212661223344"

    def test_search_empty(self, client, seeded):
        _set_auth(seeded["admin"])
        assert client.get("/api/v1/rooms/search?q=zzzz").json() == []

    def test_search_isolation_other_residence(self, client, seeded, engine):
        """L'admin de A ne trouve pas les occupants de la résidence B."""
        _set_auth(seeded["admin_b"])
        room_b = client.post("/api/v1/rooms", json={"room_number": _room_number("72")}).json()
        # Insérer un guest B + réservation B directement
        from app.models.checkin import CheckIn, CheckInStatus
        from app.models.guest import Guest

        db = Session(bind=engine)
        guest = Guest(id=uuid.uuid4(), residence_id=seeded["res_b"].id, first_name="Lucie", last_name="Saadi", phone="+212600000000")
        db.add(guest)
        db.flush()
        checkin = CheckIn(
            id=uuid.uuid4(),
            residence_id=seeded["res_b"].id,
            room_id=uuid.UUID(room_b["id"]),  # l'API renvoie l'id en str JSON
            guest_id=guest.id,
            access_code="9999#0000",
            guest_phone="+212600000000",
            status=CheckInStatus.LINK_SENT,
            number_of_guests=1,
        )
        db.add(checkin)
        db.commit()
        db.close()

        # L'admin A cherche "Saadi" → rien (résidence A)
        _set_auth(seeded["admin"])
        results = client.get("/api/v1/rooms/search?q=saadi").json()
        assert results == []


class TestGetApartment:
    """GET /api/v1/rooms/{id}"""

    def test_get_returns_full_config(self, client, seeded):
        _set_auth(seeded["admin"])
        payload = {**FULL_CONFIG, "room_number": _room_number("60")}
        created = client.post("/api/v1/rooms", json=payload).json()
        resp = client.get(f"/api/v1/rooms/{created['id']}")
        assert resp.status_code == 200
        for field in FULL_CONFIG:
            assert resp.json()[field] == payload[field]

    def test_cross_residence_get_404(self, client, seeded):
        """L'admin de A ne peut pas lire un appartement de B → 404 (pas de fuite)."""
        # Admin B crée un appartement dans sa résidence
        _set_auth(seeded["admin_b"])
        created_b = client.post(
            "/api/v1/rooms",
            json={**FULL_CONFIG, "room_number": _room_number("61"), "building_name": "Salamanca 2"},
        ).json()

        # Admin A tente de le lire → 404 (le room est hors de sa résidence)
        _set_auth(seeded["admin"])
        resp = client.get(f"/api/v1/rooms/{created_b['id']}")
        assert resp.status_code == 404
