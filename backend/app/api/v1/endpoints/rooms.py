import uuid
from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.api.deps import get_current_residence_id, require_role
from app.core.config import settings
from app.db.session import get_db
from app.models.checkin import CheckIn, CheckInStatus
from app.models.guest import Guest
from app.models.identity_document import IdentityDocument
from app.models.room import Room
from app.models.staff_profile import StaffRole
from app.schemas.auth import CurrentUser
from app.schemas.guest import GuestOut
from app.schemas.room import RoomCreate, RoomOccupantOut, RoomOut, RoomUpdate

router = APIRouter()


@router.get("", response_model=list[RoomOut])
def list_rooms(
    building: str | None = Query(None, description="Filtrer par résidence (\"Salamanca 1\" ou \"Salamanca 2\")"),
    residence_id: uuid.UUID = Depends(get_current_residence_id),
    db: Session = Depends(get_db),
):
    """Liste tous les appartements de la résidence avec leurs infos fixes.

    Supporte le filtre ``?building=Salamanca%201`` pour n'afficher que les
    appartements d'une résidence spécifique (Salamanca 1 = 9 appartements,
    Salamanca 2 = 15 appartements), comme demandé par le client.
    """
    query = db.query(Room).filter(Room.residence_id == residence_id)
    if building:
        query = query.filter(Room.building_name == building)
    rooms = query.order_by(Room.room_number).all()

    # Calcul de l'occupation : une réservation active dans la fenêtre de validité
    # Note : COMPLETED est inclus car le guest est encore sur place (check-out
    # implicite via la fenêtre de validité du lien, pas de date de sortie fixe).
    ACTIVE_STATUSES = (
        CheckInStatus.PENDING,
        CheckInStatus.LINK_SENT,
        CheckInStatus.LINK_OPENED,
        CheckInStatus.IDENTITY_VERIFIED,
        CheckInStatus.SIGNED,
        CheckInStatus.COMPLETED,
    )
    validity_window = timedelta(days=settings.RESERVATION_LINK_VALIDITY_DAYS)
    cutoff = datetime.now(timezone.utc) - validity_window
    active_bookings = db.query(CheckIn).filter(
        CheckIn.residence_id == residence_id,
        CheckIn.status.in_(ACTIVE_STATUSES),
        CheckIn.created_at >= cutoff,
    ).all()
    occupied_room_ids = {cb.room_id for cb in active_bookings}

    out = []
    for room in rooms:
        room_out = RoomOut.model_validate(room)
        room_out.is_occupied = room.id in occupied_room_ids
        out.append(room_out)
    return out


@router.get("/search", response_model=list[RoomOccupantOut])
def search_rooms(
    q: str,
    residence_id: uuid.UUID = Depends(get_current_residence_id),
    db: Session = Depends(get_db),
):
    """Search rooms by number (partial match, e.g. "20" finds 201, 202, 203...)
    and return each room's current occupant if they have an active check-in."""
    rooms = (
        db.query(Room)
        .filter(Room.residence_id == residence_id, Room.room_number.ilike(f"%{q}%"))
        .order_by(Room.room_number)
        .all()
    )

    ACTIVE_STATUSES = (
        CheckInStatus.PENDING,
        CheckInStatus.LINK_SENT,
        CheckInStatus.LINK_OPENED,
        CheckInStatus.IDENTITY_VERIFIED,
        CheckInStatus.SIGNED,
        CheckInStatus.COMPLETED,
    )

    result = []
    for room in rooms:
        checkin = (
            db.query(CheckIn)
            .filter(CheckIn.room_id == room.id, CheckIn.residence_id == residence_id, CheckIn.status.in_(ACTIVE_STATUSES))
            .order_by(CheckIn.created_at.desc())
            .first()
        )

        if not checkin:
            result.append(RoomOccupantOut(room=RoomOut.model_validate(room)))
            continue

        guest = db.query(Guest).filter(Guest.id == checkin.guest_id).first()
        doc = (
            db.query(IdentityDocument)
            .filter(
                IdentityDocument.check_in_id == checkin.id,
                IdentityDocument.is_confirmed_by_guest.is_(True),
            )
            .first()
        )

        result.append(
            RoomOccupantOut(
                room=RoomOut.model_validate(room),
                occupant=GuestOut.model_validate(guest) if guest else None,
                checkin_status=checkin.status,
                checkin_id=checkin.id,
                identity_verified=doc is not None,
                identity_mismatch=bool(doc.mismatch_fields) if doc else False,
                signed=checkin.status.value in ("signed", "completed"),
                arrival_time=checkin.arrival_time,
            )
        )

    return result


@router.get("/{room_id}", response_model=RoomOut)
def get_room(
    room_id: uuid.UUID,
    residence_id: uuid.UUID = Depends(get_current_residence_id),
    db: Session = Depends(get_db),
):
    """Détail d'un appartement avec toutes ses infos fixes."""
    room = db.query(Room).filter(Room.id == room_id, Room.residence_id == residence_id).first()
    if not room:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Appartement introuvable")
    return room


@router.post("", response_model=RoomOut, status_code=status.HTTP_201_CREATED)
def create_room(
    payload: RoomCreate,
    residence_id: uuid.UUID = Depends(get_current_residence_id),
    _admin: CurrentUser = Depends(require_role(StaffRole.ADMIN)),
    db: Session = Depends(get_db),
):
    """Crée un nouvel appartement avec ses infos fixes configurées."""
    try:
        room = Room(residence_id=residence_id, room_number=payload.room_number, floor=payload.floor)
        db.add(room)
        db.flush()
        for field in [
            "address", "google_maps_url", "parking_info", "wifi_name", "wifi_password",
            "house_rules", "arrival_instructions", "residence_guide",
            "checkin_time", "checkout_time", "useful_contacts", "building_name",
            "requires_identity_scan", "requires_signature", "access_code_reveal_mode",
        ]:
            val = getattr(payload, field, None)
            if val is not None:
                setattr(room, field, val)
        db.commit()
        db.refresh(room)
        return room
    except IntegrityError as e:
        db.rollback()
        if "uq_room_per_residence" in str(e):
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Un appartement avec ce numéro de pièce existe déjà dans cette résidence",
            )
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(e))


@router.patch("/{room_id}", response_model=RoomOut)
def update_room(
    room_id: uuid.UUID,
    payload: RoomUpdate,
    residence_id: uuid.UUID = Depends(get_current_residence_id),
    _admin: CurrentUser = Depends(require_role(StaffRole.ADMIN)),
    db: Session = Depends(get_db),
):
    """Met à jour les infos fixes d'un appartement (WiFi, adresse, parking, etc.).

    C'est ici que l'hôte configure une fois les informations par appartement,
    comme demandé dans le brief Salamanca.
    """
    room = db.query(Room).filter(Room.id == room_id, Room.residence_id == residence_id).first()
    if not room:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Appartement introuvable")

    for field, value in payload.model_dump(exclude_unset=True).items():
        setattr(room, field, value)

    db.commit()
    db.refresh(room)
    return room


@router.delete("/{room_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_room(
    room_id: uuid.UUID,
    residence_id: uuid.UUID = Depends(get_current_residence_id),
    _admin: CurrentUser = Depends(require_role(StaffRole.ADMIN)),
    db: Session = Depends(get_db),
):
    """Delete a room. Fails if the room has active check-ins."""
    room = db.query(Room).filter(Room.id == room_id, Room.residence_id == residence_id).first()
    if not room:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Room not found")

    try:
        db.delete(room)
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Cannot delete room with existing check-ins. Expire or complete them first.",
        )
