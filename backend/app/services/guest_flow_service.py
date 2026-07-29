"""Guest Flow Service — parcours client après réception du lien.

Ce service gère tout ce que le client fait après avoir ouvert son lien de
réservation : scan de la pièce d'identité, confirmation des champs OCR,
signature électronique, et envoi de l'email de confirmation récapitulatif.

Dans le workflow Salamanca (résidences meublées) :
  1. L'hôte crée la réservation → `booking_service.create_booking()`
  2. Le client ouvre le lien → `page.tsx` (welcome + bouton "Scanner mon ID")
  3. Le client scanne son ID → **ce service** → `attach_identity_document()`
  4. Le client confirme les champs → **ce service** → `confirm_identity()`
  5. Le client signe → **ce service** → `sign_and_complete()`
  6. Email récapitulatif envoyé automatiquement → **ce service** → `_send_confirmation_email()`

Ce service a été extrait de l'ancien `checkin_service.py` pour séparer
clairement le workflow client du workflow hôte.
"""

import logging
import re
import unicodedata
import uuid
from datetime import datetime, timezone

from sqlalchemy.orm import Session

from app.core.config import settings
from app.models.checkin import CheckIn, CheckInStatus
from app.models.guest import Guest
from app.models.residence import Residence
from app.models.identity_document import DocumentType, IdentityDocument
from app.models.room import Room
from app.models.signature import Signature
from app.schemas.checkin import IdentityConfirmInput, SignatureInput
from app.services import email_service, notification_service, storage_service
from app.services.booking_service import is_booking_link_expired

logger = logging.getLogger(__name__)


class CheckInExpiredError(Exception):
    """Raised when a checkin link has expired."""


def is_checkin_expired(checkin: CheckIn) -> bool:
    """Délègue à la logique d'expiration centralisée dans booking_service."""
    return is_booking_link_expired(checkin)


# ---------------------------------------------------------------------------
#  Identity document
# ---------------------------------------------------------------------------


def attach_identity_document(
    db: Session,
    residence_id: uuid.UUID,
    checkin_id: uuid.UUID,
    document_type: DocumentType,
    image_bytes: bytes,
    ocr_result: dict,
    capture_quality: dict | None = None,
) -> IdentityDocument:
    """Attache une pièce d'identité à une réservation.

    Une seule pièce d'identité par réservation (client Salamanca —
    réponse §1 : "une pièce d'identité par réservation").
    """
    checkin = db.query(CheckIn).filter(CheckIn.id == checkin_id, CheckIn.residence_id == residence_id).first()
    if checkin and is_checkin_expired(checkin):
        raise CheckInExpiredError("This check-in link has expired — please rescan the room QR code")

    image_path = storage_service.upload_identity_image(residence_id, checkin_id, image_bytes)

    if capture_quality:
        lap = capture_quality.get("laplacian_variance")
        if lap is not None:
            logger.info(
                "CAPTURE_QUALITY checkin=%s doc_type=%s laplacian_variance=%d sharpness=%s brightness=%s",
                checkin_id, document_type.value, lap,
                capture_quality.get("sharpness", "?"),
                capture_quality.get("brightness", "?"),
            )

    parsed = {**ocr_result}
    if capture_quality:
        parsed["_capture_quality"] = capture_quality

    doc = IdentityDocument(
        residence_id=residence_id,
        check_in_id=checkin_id,
        document_type=document_type,
        image_path=image_path,
        document_number=ocr_result.get("document_number"),
        expiration_date=ocr_result.get("expiration_date"),
        raw_ocr_text=ocr_result.get("raw_text"),
        parsed_fields=parsed,
    )
    db.add(doc)
    db.commit()
    db.refresh(doc)
    return doc


# ---------------------------------------------------------------------------
#  Identity confirmation helpers
# ---------------------------------------------------------------------------


def _normalize_for_compare(value: str | None) -> str:
    """Lowercase, strip accents/punctuation/extra whitespace."""
    if not value:
        return ""
    value = unicodedata.normalize("NFKD", value).encode("ascii", "ignore").decode("ascii")
    value = re.sub(r"[^a-z0-9]", "", value.lower())
    return value


def _compute_mismatches(payload: IdentityConfirmInput, ocr_fields: dict) -> dict[str, bool]:
    """Compare guest-submitted fields against what OCR extracted."""
    comparisons = {
        "first_name": (payload.first_name, ocr_fields.get("first_name")),
        "last_name": (payload.last_name, ocr_fields.get("last_name")),
        "date_of_birth": (payload.date_of_birth, ocr_fields.get("date_of_birth")),
        "nationality": (payload.nationality, ocr_fields.get("nationality")),
        "document_number": (payload.document_number, ocr_fields.get("document_number")),
    }
    mismatches = {}
    for field, (guest_value, ocr_value) in comparisons.items():
        if not ocr_value:
            continue
        if _normalize_for_compare(guest_value) != _normalize_for_compare(ocr_value):
            mismatches[field] = True
    return mismatches


def confirm_identity(
    db: Session,
    residence_id: uuid.UUID,
    checkin_id: uuid.UUID,
    payload: IdentityConfirmInput,
) -> tuple[CheckIn, dict[str, bool]]:
    """Confirme l'identité du voyageur à partir des données OCR.

    Met à jour les infos du Guest, marque le document comme confirmé,
    et passe le statut à IDENTITY_VERIFIED.
    """
    checkin = db.query(CheckIn).filter(CheckIn.id == checkin_id, CheckIn.residence_id == residence_id).first()
    if not checkin:
        raise ValueError("Check-in not found")
    if is_checkin_expired(checkin):
        raise CheckInExpiredError("This check-in link has expired — please rescan the room QR code")

    guest = db.query(Guest).filter(Guest.id == checkin.guest_id).first()
    if guest:
        guest.first_name = payload.first_name or guest.first_name
        guest.last_name = payload.last_name or guest.last_name
        guest.date_of_birth = payload.date_of_birth or guest.date_of_birth
        guest.nationality = payload.nationality or guest.nationality
        guest.gender = payload.gender or guest.gender

    doc = (
        db.query(IdentityDocument)
        .filter(IdentityDocument.check_in_id == checkin_id)
        .order_by(IdentityDocument.created_at.desc())
        .first()
    )

    mismatches: dict[str, bool] = {}
    if doc:
        mismatches = _compute_mismatches(payload, doc.parsed_fields or {})
        doc.is_confirmed_by_guest = True
        doc.document_number = payload.document_number or doc.document_number
        doc.expiration_date = payload.expiration_date or doc.expiration_date
        doc.mismatch_fields = mismatches or None

    checkin.status = CheckInStatus.IDENTITY_VERIFIED

    db.commit()
    db.refresh(checkin)
    return checkin, mismatches


# ---------------------------------------------------------------------------
#  Signature + completion → confirmation email
# ---------------------------------------------------------------------------


def sign_and_complete(db: Session, residence_id: uuid.UUID, checkin_id: uuid.UUID, payload: SignatureInput) -> CheckIn:
    """Valide la signature du client et marque la réservation comme COMPLETED.

    Enchaîne automatiquement l'envoi de l'email récapitulatif avec toutes
    les informations de l'appartement (code, WiFi, parking, règles, etc.).
    """
    checkin = db.query(CheckIn).filter(CheckIn.id == checkin_id, CheckIn.residence_id == residence_id).first()
    if not checkin:
        raise ValueError("Check-in not found")
    if is_checkin_expired(checkin):
        raise CheckInExpiredError("This check-in link has expired — please rescan the room QR code")
    if checkin.status != CheckInStatus.IDENTITY_VERIFIED:
        raise ValueError("Identity must be confirmed before signing")

    signature_path = storage_service.upload_signature_image(residence_id, checkin_id, payload.image_base64)

    signature = Signature(
        residence_id=residence_id,
        check_in_id=checkin_id,
        image_path=signature_path,
        accepted_terms=payload.accepted_terms,
        accepted_privacy_policy=payload.accepted_privacy_policy,
    )
    db.add(signature)

    checkin.status = CheckInStatus.COMPLETED
    checkin.arrival_time = datetime.now(timezone.utc)
    db.commit()
    db.refresh(checkin)

    notification_service.notify_reception_checkin_complete(residence_id, checkin)

    # Envoi automatique de l'email récapitulatif (non-bloquant)
    _send_confirmation_email(db, checkin)

    return checkin


def _send_confirmation_email(db: Session, checkin: CheckIn) -> None:
    """Envoie l'email de confirmation avec toutes les infos de l'appartement."""
    try:
        guest = db.query(Guest).filter(Guest.id == checkin.guest_id).first()
        if not guest:
            logger.warning("Guest not found for checkin %s", checkin.id)
            return

        room = db.query(Room).filter(Room.id == checkin.room_id).first()
        if not room:
            logger.warning("Room not found for checkin %s", checkin.id)
            return

        hotel = db.query(Hotel).filter(Residence.id == checkin.residence_id).first()

        email_to = checkin.guest_email or guest.email
        if not email_to:
            logger.warning("No email for guest %s", guest.id)
            return

        guest_name = guest.first_name or "Cher voyageur"
        residence_name = hotel.name if hotel else "Résidences Salamanca"

        email_service.send_confirmation_email(
            to_email=email_to,
            guest_name=guest_name,
            room_number=room.room_number,
            access_code=checkin.access_code,
            checkin_time=room.checkin_time,
            checkout_time=room.checkout_time,
            address=room.address,
            google_maps_url=room.google_maps_url,
            parking_info=room.parking_info,
            wifi_name=room.wifi_name,
            wifi_password=room.wifi_password,
            house_rules=room.house_rules,
            arrival_instructions=room.arrival_instructions,
            residence_guide=room.residence_guide,
            reception_phone=hotel.reception_phone if hotel else None,
            emergency_contact=hotel.emergency_contact if hotel else None,
            residence_name=residence_name,
        )
        logger.info("Confirmation email sent for checkin %s to %s", checkin.id, email_to)
    except Exception as e:
        logger.warning("Failed to send confirmation email for checkin %s: %s", checkin.id, e)
