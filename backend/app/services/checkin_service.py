"""Check-in Service — LEGACY QR code flow (déprécié).

Ce fichier existe uniquement pour l'ancien flux hôtel où le client scannait
un QR code pour s'enregistrer lui-même. Dans le nouveau flux Salamanca
(résidences meublées), utilisez les services suivants à la place :

  - Host workflow :  `booking_service.py`   (création de réservation)
  - Client workflow : `guest_flow_service.py` (scan ID + confirmation + signature)

⚠ Ce fichier sera supprimé quand le flux QR legacy ne sera plus utilisé.
"""

import logging
import uuid

from sqlalchemy.orm import Session

from app.models.checkin import CheckIn, CheckInStatus
from app.models.guest import Guest
from app.schemas.checkin import SignatureInput
from app.schemas.guest import GuestRegistrationInput
from app.services.booking_service import is_booking_link_expired, _BOOKING_ACTIVE_STATUSES

logger = logging.getLogger(__name__)


class CheckInExpiredError(Exception):
    """Raised when a checkin_id link has expired."""


class DuplicateCheckInError(Exception):
    """Raised when a room already has an active check-in."""


def is_checkin_expired(checkin: CheckIn) -> bool:
    """Délègue à la nouvelle logique d'expiration de booking_service."""
    return is_booking_link_expired(checkin)


def has_active_checkin_for_room(db: Session, room_id: uuid.UUID, exclude_checkin_id: uuid.UUID | None = None) -> CheckIn | None:
    """Retourne le checkin actif sur une room, s'il existe (ancien flow)."""
    q = db.query(CheckIn).filter(
        CheckIn.room_id == room_id,
        CheckIn.status.in_(_BOOKING_ACTIVE_STATUSES),
    )
    if exclude_checkin_id:
        q = q.filter(CheckIn.id != exclude_checkin_id)
    return q.first()


def start_checkin(db: Session, residence_id: uuid.UUID, room_id: uuid.UUID, payload: GuestRegistrationInput) -> CheckIn:
    """Ancien flow public — guest scanne un QR et s'enregistre lui-même.
    Conservé pour compatibilité mais n'est plus le point d'entrée principal."""
    existing = has_active_checkin_for_room(db, room_id)
    if existing:
        raise DuplicateCheckInError("Cette chambre a déjà un check-in en cours")

    guest = db.query(Guest).filter(
        Guest.residence_id == residence_id,
        Guest.phone == payload.phone,
    ).first()
    if not guest:
        guest = Guest(
            residence_id=residence_id,
            phone=payload.phone,
            email=payload.email,
        )
        db.add(guest)
        db.flush()

    checkin = CheckIn(
        residence_id=residence_id,
        room_id=room_id,
        guest_id=guest.id,
        number_of_guests=payload.number_of_guests,
        guest_phone=payload.phone,
        guest_email=payload.email or None,
        access_code="",
        status=CheckInStatus.PENDING,
    )
    db.add(checkin)
    db.commit()
    db.refresh(checkin)
    return checkin
