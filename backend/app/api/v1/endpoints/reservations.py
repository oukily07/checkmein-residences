"""Endpoints de réservation déclenchés par l'hôte (nouveau flux Salamanca).

Dans le contexte Salamanca (résidences meublées, horaires fixes, pas de
dates de séjour par réservation), l'hôte crée une réservation depuis son
dashboard — le système envoie le lien par WhatsApp (Infobip, canal
principal), avec repli email (Resend).

Mise à jour d'après les réponses client (reponses_client_salamanca.md) :
- WhatsApp = canal principal (Infobip), repli email (Resend)
- guest_name obligatoire ; guest_email optionnel (repli)
- Pas de checkin_date/checkout_date/booking_reference dans le flux
- Une seule pièce d'identité par réservation
"""

import uuid

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, status
from sqlalchemy import func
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
from fastapi import Query

from app.schemas.checkin import BookingCreateInput, BookingDetailOut, BookingListOut, BookingOut, BookingUpdateInput, PaginatedBookingList
from app.services import booking_service

router = APIRouter()


@router.post("/reservations", response_model=BookingOut, status_code=status.HTTP_201_CREATED)
def create_reservation(
    payload: BookingCreateInput,
    background_tasks: BackgroundTasks,
    residence_id: uuid.UUID = Depends(get_current_residence_id),
    current_user: CurrentUser = Depends(require_role(StaffRole.ADMIN)),
    db: Session = Depends(get_db),
):
    """Crée une réservation déclenchée par l'hôte.

    L'hôte sélectionne l'appartement, saisit le nom, le téléphone (et
    éventuellement l'email) du voyageur, colle le code TTLock — le système
    crée la réservation et envoie automatiquement le lien par WhatsApp
    (Infobip), avec repli email (Resend).

    L'envoi du lien est différé en arrière-plan (``BackgroundTasks``) : le
    POST répond immédiatement, l'appel réseau Infobip (0,5-2 s) ne retarde
    plus le formulaire hôte. ``delivery_status`` est posé par la tâche de
    fond et réapparaît au prochain rafraîchissement de la liste.
    """
    # Vérifier que la room existe et appartient à cet hôtel. Le verrou
    # FOR UPDATE est pris ICI (au lieu de dans create_booking) : la room est
    # passée au service qui évite ainsi une seconde requête — deux POST
    # simultanés se sérialisent toujours sur la même ligne verrouillée, et le
    # conflit est ensuite vu par le check de create_booking.
    room = db.query(Room).filter(
        Room.id == payload.room_id,
        Room.residence_id == residence_id,
        Room.is_active.is_(True),
    ).with_for_update().first()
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
            background=background_tasks,
            room=room,
        )
    except booking_service.DuplicateBookingError as e:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=str(e),
        )

    room_number = room.room_number
    return _booking_to_out(db, checkin, room_number)


@router.get("/reservations/{booking_id}", response_model=BookingDetailOut)
def get_reservation(
    booking_id: uuid.UUID,
    residence_id: uuid.UUID = Depends(get_current_residence_id),
    db: Session = Depends(get_db),
):
    """Détail complet d'une réservation."""
    checkin = db.query(CheckIn).filter(
        CheckIn.id == booking_id,
        CheckIn.residence_id == residence_id,
    ).first()
    if not checkin:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Réservation introuvable")

    return _booking_to_detail_out(db, checkin)


@router.patch("/reservations/{booking_id}", response_model=BookingOut)
def update_reservation(
    booking_id: uuid.UUID,
    payload: BookingUpdateInput,
    residence_id: uuid.UUID = Depends(get_current_residence_id),
    current_user: CurrentUser = Depends(require_role(StaffRole.ADMIN)),
    db: Session = Depends(get_db),
):
    """Modifie une réservation existante (avant complétion). Tous les champs
    sont optionnels — seuls ceux fournis sont mis à jour."""
    try:
        checkin = booking_service.update_booking(
            db,
            residence_id=residence_id,
            booking_id=booking_id,
            updates=payload.model_dump(exclude_unset=True),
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
    """Renvoyer le lien au client (WhatsApp en principal, repli email)."""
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


@router.get("/reservations", response_model=PaginatedBookingList)
def list_reservations(
    page: int = Query(default=1, ge=1, description="Page number"),
    per_page: int = Query(default=20, ge=1, le=100, alias="per_page"),
    status: str | None = Query(default=None, description="Filtrer par statut (link_sent, completed, etc.)"),
    building: str | None = Query(default=None, description="Filtrer par résidence (Salamanca 1, Salamanca 2)"),
    q: str | None = Query(default=None, description="Recherche par nom ou téléphone du client"),
    residence_id: uuid.UUID = Depends(get_current_residence_id),
    db: Session = Depends(get_db),
):
    """Liste paginée des réservations pour le dashboard hôte.

    Supporte la pagination (?page=1&per_page=20), le filtrage par statut
    (?status=link_sent), par résidence (?building=Salamanca%201) et la
    recherche par nom/téléphone (?q=...).

    Triée par date de création décroissante (les plus récentes d'abord).
    """
    query = db.query(CheckIn).filter(CheckIn.residence_id == residence_id)

    # Filtre par statut
    if status:
        try:
            status_enum = CheckInStatus(status)
            query = query.filter(CheckIn.status == status_enum)
        except ValueError:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail=f"Statut invalide : {status}",
            )

    # Filtre par résidence (join Room)
    if building:
        query = query.join(Room, CheckIn.room_id == Room.id)
        query = query.filter(Room.building_name == building)

    # Recherche par nom ou téléphone (join Guest)
    if q:
        query = query.join(Guest, CheckIn.guest_id == Guest.id).filter(
            Guest.first_name.ilike(f"%{q}%")
            | Guest.last_name.ilike(f"%{q}%")
            | CheckIn.guest_phone.ilike(f"%{q}%")
        )

    # Pagination + tri + total en UNE requête : `COUNT(*) OVER ()` calcule le
    # nombre de lignes du filtre complet AVANT le LIMIT/OFFSET (sémantique
    # identique à un .count() séparé) — on élimine un aller-retour DB (~80 ms).
    rows = (
        query.with_entities(CheckIn, func.count().over().label("_total"))
        .order_by(CheckIn.created_at.desc())
        .offset((page - 1) * per_page)
        .limit(per_page)
        .all()
    )
    checkins = [r[0] for r in rows]
    total = rows[0][1] if rows else 0

    # Bulk-load Room + Guest + IdentityDocument en 3 requêtes au lieu de 3N
    # (N+1 fix) : chaque boucle qui interrogeait la base par réservation a été
    # remplacée par un IN groupé — sur une page de 20 réservations, 60
    # requêtes (20 Room + 20 Guest + 20 IdentityDocument) deviennent 3.
    checkin_ids = [c.id for c in checkins]
    room_map = {r.id: r for r in db.query(Room).filter(Room.id.in_([c.room_id for c in checkins])).all()}
    guest_map = {g.id: g for g in db.query(Guest).filter(Guest.id.in_([c.guest_id for c in checkins])).all()}
    doc_map = {}
    if checkin_ids:
        doc_map = {
            d.check_in_id: d
            for d in db.query(IdentityDocument)
            .filter(
                IdentityDocument.check_in_id.in_(checkin_ids),
                IdentityDocument.is_confirmed_by_guest.is_(True),
            )
            .all()
        }

    out = []
    for c in checkins:
        room = room_map.get(c.room_id)
        guest = guest_map.get(c.guest_id)
        doc = doc_map.get(c.id)

        booking_url = (
            f"{settings.FRONTEND_URL}/r/{c.link_token}"
            if c.link_token else None
        )
        out.append(BookingListOut(
            id=c.id,
            room_number=room.room_number if room else "?",
            building_name=room.building_name if room else None,
            guest_first_name=guest.first_name if guest else None,
            guest_last_name=guest.last_name if guest else None,
            guest_phone=c.guest_phone,
            status=c.status,
            stay_duration=c.stay_duration,
            checkin_date=c.checkin_date,
            checkout_date=c.checkout_date,
            identity_verified=doc is not None,
            signed=c.status in (CheckInStatus.SIGNED, CheckInStatus.COMPLETED),
            access_code=c.access_code,
            sent_at=c.sent_at,
            delivery_status=c.delivery_status,
            booking_url=booking_url,
            created_at=c.created_at,
        ))

    return PaginatedBookingList(
        items=out,
        total=total,
        page=page,
        per_page=per_page,
        total_pages=max(1, (total + per_page - 1) // per_page),
    )


def _booking_to_out(db: Session, checkin: CheckIn, room_number: str) -> BookingOut:
    """Convertit un CheckIn en BookingOut pour les réponses."""
    # db.get interroge l'identity map d'abord : sur le POST /reservations le
    # guest vient d'être créé dans cette session → 0 requête (évite d'ouvrir
    # une 2e transaction ~240 ms sur le pooler). Sur les autres chemins
    # (GET / detail), il retombe sur un SELECT normal.
    guest = db.get(Guest, checkin.guest_id)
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
        stay_duration=checkin.stay_duration,
        checkin_date=checkin.checkin_date,
        checkout_date=checkin.checkout_date,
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


def _booking_to_detail_out(db: Session, checkin: CheckIn) -> BookingDetailOut:
    """Convertit un CheckIn en BookingDetailOut pour la page détail."""
    guest = db.query(Guest).filter(Guest.id == checkin.guest_id).first()
    room = db.query(Room).filter(Room.id == checkin.room_id).first()
    doc = (
        db.query(IdentityDocument)
        .filter(IdentityDocument.check_in_id == checkin.id, IdentityDocument.is_confirmed_by_guest.is_(True))
        .first()
    )

    booking_url = (
        f"{settings.FRONTEND_URL}/r/{checkin.link_token}"
        if checkin.link_token else None
    )

    return BookingDetailOut(
        id=checkin.id,
        room_id=checkin.room_id,
        guest_id=checkin.guest_id,
        created_by_staff_id=checkin.created_by_staff_id,
        status=checkin.status,
        number_of_guests=checkin.number_of_guests,
        stay_duration=checkin.stay_duration,
        checkin_date=checkin.checkin_date,
        checkout_date=checkin.checkout_date,
        access_code=checkin.access_code,
        guest_phone=checkin.guest_phone,
        guest_email=checkin.guest_email,
        sent_at=checkin.sent_at,
        delivery_status=checkin.delivery_status,
        booking_url=booking_url,
        arrival_time=checkin.arrival_time,
        created_at=checkin.created_at,
        updated_at=checkin.updated_at,
        guest_first_name=guest.first_name if guest else None,
        guest_last_name=guest.last_name if guest else None,
        room_number=room.room_number if room else "?",
        building_name=room.building_name if room else None,
        floor=room.floor if room else None,
        address=room.address if room else None,
        wifi_name=room.wifi_name if room else None,
        wifi_password=room.wifi_password if room else None,
        checkin_time=room.checkin_time if room else None,
        checkout_time=room.checkout_time if room else None,
        parking_info=room.parking_info if room else None,
        identity_verified=doc is not None,
        signed=checkin.status in (CheckInStatus.SIGNED, CheckInStatus.COMPLETED),
        identity_doc_type=doc.document_type.value if doc else None,
        identity_doc_number=doc.document_number if doc else None,
        identity_confirmed_at=doc.created_at if doc else None,
    )
