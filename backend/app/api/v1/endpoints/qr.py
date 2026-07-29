import uuid

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, ConfigDict
from sqlalchemy.orm import Session

from app.db.session import get_db
from app.models.room import Room
from app.schemas.residence import ResidencePublicOut
from app.schemas.room import RoomOut
from app.services import booking_service, residence_service, room_service

router = APIRouter()


@router.get("/{code}", response_model=ResidencePublicOut)
def resolve_room_code(code: str, db: Session = Depends(get_db)):
    """Public, unauthenticated endpoint — this is what
    /r/<code> hits first to render the welcome page.
    No room selection required from the guest, per the spec: the code
    alone identifies residence + room."""
    qr = room_service.resolve_qr_code(db, code)
    if not qr:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Invalid or inactive QR code")

    residence = residence_service.get_residence(db, qr.residence_id)
    if not residence:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Residence not found")

    return residence


# ── Résolution d'un lien de réservation (nouveau flux) ──


class BookingPublicOut(BaseModel):
    """Infos affichées au client qui ouvre son lien de réservation."""
    model_config = ConfigDict(from_attributes=True)

    booking_id: uuid.UUID
    status: str
    number_of_guests: int
    guest_phone: str
    guest_email: str | None
    access_code: str

    # Infos de l'appartement
    room_number: str
    floor: str | None
    building_name: str | None
    address: str | None
    google_maps_url: str | None
    parking_info: str | None
    wifi_name: str | None
    wifi_password: str | None
    house_rules: str | None
    arrival_instructions: str | None
    residence_guide: str | None
    checkin_time: str | None
    checkout_time: str | None
    requires_identity_scan: bool
    requires_signature: bool
    access_code_reveal_mode: str

    # Infos de la résidence
    residence_name: str
    residence_logo_url: str | None
    welcome_message: str | None
    reception_phone: str | None
    emergency_contact: str | None


@router.get("/{code}/booking", response_model=BookingPublicOut)
def resolve_booking_link(code: str, db: Session = Depends(get_db)):
    """Public endpoint — résout un lien de réservation (link_token) et
    retourne les infos de la réservation + de l'appartement + de la résidence."""
    checkin = booking_service.get_booking_for_guest(db, code)
    if not checkin:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Invalid or expired booking link")

    room = db.query(Room).filter(Room.id == checkin.room_id).first()
    hotel = residence_service.get_hotel(db, checkin.residence_id)

    if not room or not hotel:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Booking data not found")

    return BookingPublicOut(
        booking_id=checkin.id,
        status=checkin.status.value if hasattr(checkin.status, 'value') else str(checkin.status),
        number_of_guests=checkin.number_of_guests or 1,
        guest_phone=checkin.guest_phone,
        guest_email=checkin.guest_email,
        access_code=checkin.access_code,
        # Pas de dates de séjour par réservation (horaires fixes par appartement)
        # Room
        room_number=room.room_number,
        floor=room.floor,
        building_name=room.building_name,
        address=room.address,
        google_maps_url=room.google_maps_url,
        parking_info=room.parking_info,
        wifi_name=room.wifi_name,
        wifi_password=room.wifi_password,
        house_rules=room.house_rules,
        arrival_instructions=room.arrival_instructions,
        residence_guide=room.residence_guide,
        checkin_time=room.checkin_time,
        checkout_time=room.checkout_time,
        requires_identity_scan=room.requires_identity_scan,
        requires_signature=room.requires_signature,
        access_code_reveal_mode=room.access_code_reveal_mode,
        # Residence
        residence_name=hotel.name,
        residence_logo_url=hotel.logo_url,
        welcome_message=hotel.welcome_message,
        reception_phone=hotel.reception_phone,
        emergency_contact=hotel.emergency_contact,
    )
