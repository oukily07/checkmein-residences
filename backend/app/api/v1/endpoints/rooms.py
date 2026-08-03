import uuid
from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import or_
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

# Statuts d'une réservation "active" sur un appartement. Source unique pour
# list_rooms ET search_rooms (ils étaient dupliqués et ont déjà divergé une fois).
# Note : COMPLETED est inclus car le guest est encore sur place — le check-out
# est implicite via la fenêtre de validité du lien, pas une date de sortie fixe.
_ACTIVE_STATUSES = (
    CheckInStatus.PENDING,
    CheckInStatus.LINK_SENT,
    CheckInStatus.LINK_OPENED,
    CheckInStatus.IDENTITY_VERIFIED,
    CheckInStatus.SIGNED,
    CheckInStatus.COMPLETED,
)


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
    # (check-out implicite via la fenêtre de validité du lien, pas de date de sortie).
    validity_window = timedelta(days=settings.RESERVATION_LINK_VALIDITY_DAYS)
    cutoff = datetime.now(timezone.utc) - validity_window
    active_bookings = db.query(CheckIn).filter(
        CheckIn.residence_id == residence_id,
        CheckIn.status.in_(_ACTIVE_STATUSES),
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
    """Recherche par numéro d'appartement (partiel, "20" trouve 201, 202, 203…)
    OU par occupant (nom, prénom ou téléphone), et renvoie pour chaque
    appartement l'occupant actuel (réservation active dans la fenêtre de
    validité) et son statut.

    Règle de disambiguation : si un appartement matche le numéro, on le traite
    comme une recherche d'appartement — on ne matche pas les téléphones en
    sous-chaîne (ça ferait remonter tous les logements dont un client a "20"
    dans son numéro). Ce n'est que si AUCUN appartement ne matche qu'on
    cherche un occupant (ex. "Dupont" ou "661223")."""
    # Fenêtre de validité identique à list_rooms : une réservation COMPLETED
    # ancienne sort de la fenêtre (l'appartement redevient libre) — les deux
    # endpoints de la même résidence restent cohérents.
    validity_window = timedelta(days=settings.RESERVATION_LINK_VALIDITY_DAYS)
    cutoff = datetime.now(timezone.utc) - validity_window

    rooms = (
        db.query(Room)
        .filter(Room.residence_id == residence_id, Room.room_number.ilike(f"%{q}%"))
        .order_by(Room.room_number)
        .all()
    )

    # Aucun appartement ne matche → chercher l'occupant par nom ou téléphone
    # (ex. taper "Dupont" ou "661223" trouve son logement).
    if not rooms:
        guest_matches = (
            db.query(Guest)
            .filter(
                Guest.residence_id == residence_id,
                or_(
                    Guest.first_name.ilike(f"%{q}%"),
                    Guest.last_name.ilike(f"%{q}%"),
                    Guest.phone.ilike(f"%{q}%"),
                ),
            )
            .all()
        )
        if guest_matches:
            guest_ids = [g.id for g in guest_matches]
            matched_room_ids = {
                c.room_id
                for c in db.query(CheckIn)
                .filter(
                    CheckIn.residence_id == residence_id,
                    CheckIn.guest_id.in_(guest_ids),
                    CheckIn.status.in_(_ACTIVE_STATUSES),
                    CheckIn.created_at >= cutoff,
                )
                .all()
            }
            if matched_room_ids:
                rooms = (
                    db.query(Room)
                    .filter(Room.id.in_(matched_room_ids), Room.residence_id == residence_id)
                    .order_by(Room.room_number)
                    .all()
                )

    if not rooms:
        return []

    # Chargement groupé (anti N+1) : un seul CheckIn actif par appartement,
    # puis Guests et documents d'identité en 2 requêtes.
    checkins = (
        db.query(CheckIn)
        .filter(
            CheckIn.room_id.in_([r.id for r in rooms]),
            CheckIn.residence_id == residence_id,
            CheckIn.status.in_(_ACTIVE_STATUSES),
            CheckIn.created_at >= cutoff,
        )
        .order_by(CheckIn.created_at.desc())
        .all()
    )
    latest_by_room: dict[uuid.UUID, CheckIn] = {}
    for c in checkins:
        latest_by_room.setdefault(c.room_id, c)

    checkin_ids = [c.id for c in latest_by_room.values()]
    guest_map = {
        g.id: g
        for g in db.query(Guest).filter(Guest.id.in_([c.guest_id for c in latest_by_room.values()])).all()
    }
    doc_map = {
        d.check_in_id: d
        for d in db.query(IdentityDocument)
        .filter(
            IdentityDocument.check_in_id.in_(checkin_ids),
            IdentityDocument.is_confirmed_by_guest.is_(True),
        )
        .all()
    }

    result = []
    for room in rooms:
        checkin = latest_by_room.get(room.id)
        if not checkin:
            result.append(RoomOccupantOut(room=RoomOut.model_validate(room)))
            continue

        guest = guest_map.get(checkin.guest_id)
        doc = doc_map.get(checkin.id)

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
        # Postgres nomme la contrainte ("uq_room_per_residence") ; SQLite
        # n'en met pas le nom mais référence les colonnes ("UNIQUE constraint
        # failed: rooms.residence_id, rooms.room_number"). On couvre les deux.
        if "uq_room_per_residence" in str(e) or "rooms.room_number" in str(e):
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
