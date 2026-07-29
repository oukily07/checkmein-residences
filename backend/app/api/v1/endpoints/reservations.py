"""Endpoints de réservation déclenchés par l'hôte (nouveau flux Salamanca).

Dans le contexte Salamanca (résidences meublées, horaires fixes, pas de
dates de séjour par réservation), l'hôte crée une réservation depuis son
dashboard — le système envoie un email via Resend (canal principal).

Mise à jour d'après les réponses client (reponses_client_salamanca.md) :
- Email = canal principal (Resend), pas WhatsApp
- guest_name + guest_email obligatoires
- Pas de checkin_date/checkout_date/booking_reference dans le flux
- Une seule pièce d'identité par réservation
"""

import uuid

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from app.api.deps import get_current_residence_id, require_role
from app.db.session import get_db
from app.core.config import settings
from app.models.checkin import CheckIn, CheckInStatus
from app.models.guest import Guest
from app.models.identity_document import IdentityDocument
from app.models.room import Room
from app.models.staff_profile import StaffRole
from app.schemas.auth import CurrentUser
from app.schemas.checkin import BookingCreateInput, BookingListOut, BookingOut
from app.services import booking_service

router = APIRouter()


@router.post("/reservations", response_model=BookingOut, status_code=status.HTTP_201_CREATED)
def create_reservation(
    payload: BookingCreateInput,
    residence_id: uuid.UUID = Depends(get_current_residence_id),
    current_user: CurrentUser = Depends(require_role(StaffRole.ADMIN)),
    db: Session = Depends(get_db),
):
    """Crée une réservation déclenchée par l'hôte.

    L'hôte sélectionne l'appartement, saisit le nom, l'email et le
    téléphone du voyageur, colle le code TTLock — le système crée la
    réservation et envoie automatiquement le lien par email (Resend).
    """
    # Vérifier que la room existe et appartient à cet hôtel
    room = db.query(Room).filter(
        Room.id == payload.room_id,
        Room.residence_id == residence_id,
        Room.is_active.is_(True),
    ).first()
    if not room:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Appartement introuvable ou inactif",
        )

    try:
        checkin = booking_service.create_booking(
            db,
            residence_id=residence_id,
            staff_id=current_user.id,
            payload=payload,
        )
    except booking_service.DuplicateBookingError as e:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=str(e),
        )

    room_number = room.room_number
    return _booking_to_out(db, checkin, room_number)


@router.patch("/reservations/{booking_id}", response_model=BookingOut)
def update_reservation(
    booking_id: uuid.UUID,
    payload: BookingCreateInput,
    residence_id: uuid.UUID = Depends(get_current_residence_id),
    current_user: CurrentUser = Depends(require_role(StaffRole.ADMIN)),
    db: Session = Depends(get_db),
):
    """Modifie une réservation existante (avant complétion)."""
    try:
        checkin = booking_service.update_booking(
            db,
            residence_id=residence_id,
            booking_id=booking_id,
            guest_phone=payload.guest_phone,
            guest_email=payload.guest_email,
            guest_name=payload.guest_name,
            access_code=payload.access_code,
            number_of_guests=payload.number_of_guests,
        )
    except booking_service.BookingNotFoundError as e:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(e))
    except ValueError as e:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(e))

    room = db.query(Room).filter(Room.id == checkin.room_id).first()
    return _booking_to_out(db, checkin, room.room_number if room else "?")


@router.post("/reservations/{booking_id}/resend", response_model=BookingOut)
def resend_booking_link(
    booking_id: uuid.UUID,
    residence_id: uuid.UUID = Depends(get_current_residence_id),
    current_user: CurrentUser = Depends(require_role(StaffRole.ADMIN)),
    db: Session = Depends(get_db),
):
    """Renvoyer le lien par email au client."""
    try:
        checkin = booking_service.resend_booking_link(db, residence_id, booking_id)
    except booking_service.BookingNotFoundError as e:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(e))
    except booking_service.BookingSendError as e:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=f"Échec de l'envoi par email : {e}",
        )
    except ValueError as e:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(e))

    room = db.query(Room).filter(Room.id == checkin.room_id).first()
    return _booking_to_out(db, checkin, room.room_number if room else "?")


@router.post("/reservations/{booking_id}/cancel", response_model=BookingOut)
def cancel_reservation(
    booking_id: uuid.UUID,
    residence_id: uuid.UUID = Depends(get_current_residence_id),
    current_user: CurrentUser = Depends(require_role(StaffRole.ADMIN)),
    db: Session = Depends(get_db),
):
    """Annuler une réservation et invalider son lien."""
    try:
        checkin = booking_service.cancel_booking(db, residence_id, booking_id)
    except booking_service.BookingNotFoundError as e:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(e))
    except ValueError as e:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(e))

    room = db.query(Room).filter(Room.id == checkin.room_id).first()
    return _booking_to_out(db, checkin, room.room_number if room else "?")


@router.get("/reservations", response_model=list[BookingListOut])
def list_reservations(
    residence_id: uuid.UUID = Depends(get_current_residence_id),
    db: Session = Depends(get_db),
):
    """Liste des réservations pour le dashboard hôte.

    Triée par date de création décroissante (les plus récentes d'abord).
    Pas de WebSocket nécessaire — un simple rafraîchissement suffit.
    """
    checkins = (
        db.query(CheckIn)
        .filter(CheckIn.residence_id == residence_id)
        .order_by(CheckIn.created_at.desc())
        .all()
    )
    out = []
    for c in checkins:
        room = db.query(Room).filter(Room.id == c.room_id).first()
        guest = db.query(Guest).filter(Guest.id == c.guest_id).first()
        doc = (
            db.query(IdentityDocument)
            .filter(IdentityDocument.check_in_id == c.id, IdentityDocument.is_confirmed_by_guest.is_(True))
            .first()
        )

        booking_url = (
            f"{settings.FRONTEND_URL}/r/{c.link_token}"
            if c.link_token else None
        )
        out.append(BookingListOut(
            id=c.id,
            room_number=room.room_number if room else "?",
            guest_first_name=guest.first_name if guest else None,
            guest_last_name=guest.last_name if guest else None,
            guest_phone=c.guest_phone,
            status=c.status,
            identity_verified=doc is not None,
            signed=c.status in (CheckInStatus.SIGNED, CheckInStatus.COMPLETED),
            access_code=c.access_code,
            sent_at=c.sent_at,
            delivery_status=c.delivery_status,
            booking_url=booking_url,
            created_at=c.created_at,
        ))
    return out


def _booking_to_out(db: Session, checkin: CheckIn, room_number: str) -> BookingOut:
    """Convertit un CheckIn en BookingOut pour les réponses."""
    guest = db.query(Guest).filter(Guest.id == checkin.guest_id).first()
    booking_url = (
        f"{settings.FRONTEND_URL}/r/{checkin.link_token}"
        if checkin.link_token else None
    )
    return BookingOut(
        id=checkin.id,
        room_id=checkin.room_id,
        guest_id=checkin.guest_id,
        created_by_staff_id=checkin.created_by_staff_id,
        status=checkin.status,
        number_of_guests=checkin.number_of_guests,
        access_code=checkin.access_code,
        guest_name=guest.first_name if guest else None,
        guest_phone=checkin.guest_phone,
        guest_email=checkin.guest_email,
        sent_at=checkin.sent_at,
        delivery_status=checkin.delivery_status,
        booking_url=booking_url,
        arrival_time=checkin.arrival_time,
        created_at=checkin.created_at,
    )
