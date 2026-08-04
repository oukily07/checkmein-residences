"""Endpoint de résolution de lien de réservation.

Dans le flux Salamanca (résidences meublées), le client reçoit un lien
sécurisé par WhatsApp (repli email), pas de QR code. Ce module gère la
résolution de ce lien et le dévoilement conditionnel des données sensibles.
"""

import uuid

from fastapi import APIRouter, Depends, HTTPException, Request, status
from pydantic import BaseModel, ConfigDict
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.rate_limit import limiter
from app.db.session import get_db
from app.models.checkin import CheckInStatus
from app.models.room import Room
from app.services import booking_service, residence_service
from app.services.email_service import EMAIL_LANGS

router = APIRouter()


class BookingPublicOut(BaseModel):
    """Infos affichées au client qui ouvre son lien de réservation."""
    model_config = ConfigDict(from_attributes=True)

    booking_id: uuid.UUID
    status: str
    number_of_guests: int
    # guest_phone et guest_email sont masqués avant vérification d'identité
    guest_phone: str | None = None
    guest_email: str | None = None
    access_code: str | None = None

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
@limiter.limit(settings.RATE_LIMIT_CHECKIN_IDENTITY)
def resolve_booking_link(request: Request, code: str, lang: str | None = None, db: Session = Depends(get_db)):
    """Public endpoint — résout un lien de réservation (link_token) et
    retourne les infos de la réservation + de l'appartement + de la résidence.

    Effets de bord sécurisés :
    - Marque le lien comme LINK_OPENED si ce n'était pas déjà fait.
    - Ne retourne le code d'accès QU'après vérification d'identité (Sécurité §5).
    """
    checkin = booking_service.get_booking_for_guest(db, code)
    if not checkin:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Invalid or expired booking link")

    # Vérifier l'expiration via la même logique que les autres endpoints
    if booking_service.is_booking_link_expired(checkin):
        raise HTTPException(
            status_code=status.HTTP_410_GONE,
            detail="This booking link has expired — please request a new link from the residence",
        )

    room = db.query(Room).filter(Room.id == checkin.room_id).first()
    residence = residence_service.get_residence(db, checkin.residence_id)

    if not room or not residence:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Booking data not found")

    # Marquer le lien comme ouvert (LINK_OPENED) si nécessaire, et mémoriser
    # la langue choisie par le client (fr/en/es/de/ar) pour les emails
    changed = False
    if checkin.status in (CheckInStatus.LINK_SENT, CheckInStatus.PENDING):
        checkin.status = CheckInStatus.LINK_OPENED
        changed = True
    if lang in EMAIL_LANGS and checkin.language != lang:
        checkin.language = lang
        changed = True
    if changed:
        db.commit()

    # ════════════════════════════════════════════════════════════════
    # SÉCURITÉ : données sensibles de l'appartement masquées tant que
    # l'identité du guest n'est pas vérifiée.
    #
    # Principe : utilise `access_code_reveal_mode` pour décider si
    # les données opérationnelles sont visibles immédiatement ou
    # seulement après vérification d'identité.
    #
    # - "immediate" → le code/les infos sont visibles tout de suite
    # - "after_identity" → le code/les infos ne sont visibles qu'après
    #   que le guest a confirmé son identité (IDENTITY_VERIFIED+)
    #
    # Seules les infos suivantes restent toujours visibles :
    #  - booking_id, status, guest_phone, guest_email  (trace)
    #  - room_number, building_name                     (repère)
    #  - requires_identity_scan, requires_signature     (info flux)
    #  - access_code_reveal_mode                        (info flux)
    #  - residence_name, logo, welcome, téléphones      (accueil)
    #
    # Voir : réponse client Salamanca §5, §7
    # ════════════════════════════════════════════════════════════════
    verified_statuses = {CheckInStatus.IDENTITY_VERIFIED, CheckInStatus.SIGNED, CheckInStatus.COMPLETED}
    verified = (room.access_code_reveal_mode == "immediate") or checkin.status in verified_statuses

    # PII (phone/email) masqué avant vérification d'identité
    guest_phone_display = checkin.guest_phone if verified else None
    guest_email_display = checkin.guest_email if verified else None

    return BookingPublicOut(
        # ── Toujours visibles ──
        booking_id=checkin.id,
        status=checkin.status.value if hasattr(checkin.status, 'value') else str(checkin.status),
        number_of_guests=checkin.number_of_guests or 1,
        guest_phone=guest_phone_display,
        guest_email=guest_email_display,
        room_number=room.room_number,
        building_name=room.building_name,
        requires_identity_scan=room.requires_identity_scan,
        requires_signature=room.requires_signature,
        access_code_reveal_mode=room.access_code_reveal_mode,
        residence_name=residence.name,
        residence_logo_url=residence.logo_url,
        welcome_message=residence.welcome_message,
        reception_phone=residence.reception_phone,
        emergency_contact=residence.emergency_contact,

        # ── Masqués jusqu'à vérification ──
        access_code=checkin.access_code if verified else None,
        address=room.address if verified else None,
        google_maps_url=room.google_maps_url if verified else None,
        parking_info=room.parking_info if verified else None,
        floor=room.floor if verified else None,
        wifi_name=room.wifi_name if verified else None,
        wifi_password=room.wifi_password if verified else None,
        house_rules=room.house_rules if verified else None,
        arrival_instructions=room.arrival_instructions if verified else None,
        residence_guide=room.residence_guide if verified else None,
        checkin_time=room.checkin_time if verified else None,
        checkout_time=room.checkout_time if verified else None,
    )
