"""Fixtures dédiées aux tests de réservation (booking_service).

Utilise SQLite en mémoire pour éviter une connexion PostgreSQL réelle.
"""

import uuid
from datetime import datetime, timezone
from collections.abc import Generator

import pytest
from sqlalchemy import create_engine, event
from sqlalchemy.orm import Session, sessionmaker

from app.db.base import Base
from app.core.config import settings
from app.models.residence import Residence
from app.models.room import Room
from app.models.guest import Guest
from app.models.checkin import CheckIn, CheckInStatus
from app.models.identity_document import IdentityDocument
from app.models.staff_profile import StaffProfile, StaffRole


@pytest.fixture(scope="module")
def engine():
    """SQLite in-memory engine with referential integrity."""
    e = create_engine("sqlite:///:memory:", echo=False)

    # Enable FK enforcement in SQLite
    @event.listens_for(e, "connect")
    def _set_sqlite_pragma(dbapi_connection, connection_record):
        cursor = dbapi_connection.cursor()
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.close()

    Base.metadata.create_all(bind=e)
    yield e
    Base.metadata.drop_all(bind=e)


@pytest.fixture
def db_session(engine) -> Generator[Session, None, None]:
    """Fournit une session SQLAlchemy transactionnelle isolée."""
    connection = engine.connect()
    transaction = connection.begin()
    session = Session(bind=connection)

    yield session

    session.close()
    transaction.rollback()
    connection.close()


@pytest.fixture
def residence(db_session: Session) -> Residence:
    r = Residence(
        id=uuid.uuid4(),
        name="Salamanca Test",
        is_active=True,
    )
    db_session.add(r)
    db_session.flush()
    return r


@pytest.fixture
def residence2(db_session: Session) -> Residence:
    r = Residence(
        id=uuid.uuid4(),
        name="Salamanca 2 Test",
        slug="salamanca-2-test",
        is_active=True,
    )
    db_session.add(r)
    db_session.flush()
    return r


@pytest.fixture
def room(db_session: Session, residence: Residence) -> Room:
    rm = Room(
        id=uuid.uuid4(),
        room_number="101",
        residence_id=residence.id,
        is_active=True,
        building_name="Salamanca 1",
        floor="1",
        address="123 Rue Test",
        wifi_name="TestWiFi",
        wifi_password="test123",
        checkin_time="15:00",
        checkout_time="11:00",
        parking_info="Place 42",
        requires_identity_scan=True,
        requires_signature=True,
        access_code_reveal_mode="on_arrival",
    )
    db_session.add(rm)
    db_session.flush()
    return rm


@pytest.fixture
def staff_profile(db_session: Session, residence: Residence) -> StaffProfile:
    sp = StaffProfile(
        id=uuid.uuid4(),
        email="admin@test.com",
        full_name="Admin Test",
        residence_id=residence.id,
        role=StaffRole.ADMIN,
    )
    db_session.add(sp)
    db_session.flush()
    return sp
