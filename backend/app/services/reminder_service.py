"""Check-out reminder for Résidences Salamanca.

Envoie un rappel de check-out la veille du départ estimé, à l'heure de
check-out configurée sur l'appartement, via EMAIL (Resend) ET WhatsApp
(Infobip) — les deux canaux, pas un fallback.

Contexte Salamanca (horaires fixes) :
- Il n'y a pas de date de séjour par réservation (checkout_date n'est pas
  renseigné). On estime le départ comme :
    estimated_checkout = booking.created_at + RESERVATION_LINK_VALIDITY_DAYS
- Le rappel est envoyé la veille de cette date estimée
- L'heure d'envoi est celle du checkout_time configuré sur l'appartement

Chaque appartement (Room) a son propre checkout_time car les différents
bâtiments de la résidence ont des politiques de départ différentes.
"""

import logging
import uuid
from datetime import date, datetime, timedelta, timezone

from sqlalchemy.orm import Session

from app.db.session import SessionLocal
from app.models.checkin import CheckIn, CheckInStatus
from app.models.guest import Guest
from app.models.message_thread import ThreadChannel
from app.models.reminder_log import ReminderLog, ReminderType
from app.models.room import Room
from app.services import email_service, messaging_service
from app.core.config import settings

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Template names — must be approved in the Infobip / Meta dashboard.
# ---------------------------------------------------------------------------
CHECKOUT_TEMPLATE_NAME = "checkout_reminder"

# ---------------------------------------------------------------------------
# Timing
# ---------------------------------------------------------------------------

# Jours avant le checkout estimé pour envoyer le rappel.
# 1 = envoyer la veille.
LEAD_DAYS = 1

# Heure par défaut si l'appartement n'a pas de checkout_time configuré.
DEFAULT_CHECKOUT_SEND_TIME = "11:00"


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _parse_time_str(time_str: str | None) -> tuple[int, int] | None:
    """Parse "HH:MM" into (hour, minute). Returns None on failure."""
    if not time_str:
        return None
    try:
        parts = time_str.strip().split(":")
        return int(parts[0]), int(parts[1])
    except (ValueError, IndexError):
        return None


def _minutes_since_midnight(hour: int, minute: int) -> int:
    return hour * 60 + minute


def _target_minutes_from_time_str(time_str: str | None, default: str = "11:00") -> int:
    parsed = _parse_time_str(time_str)
    if parsed is None:
        parsed = _parse_time_str(default)
    if parsed is None:
        return 11 * 60  # fallback 11:00
    return _minutes_since_midnight(*parsed)


def _already_sent_today(db: Session, check_in_id: uuid.UUID, reminder_type: ReminderType, today: date) -> bool:
    return (
        db.query(ReminderLog)
        .filter(
            ReminderLog.check_in_id == check_in_id,
            ReminderLog.reminder_type == reminder_type,
            ReminderLog.reminder_date == today.isoformat(),
        )
        .first()
        is not None
    )


def _estimated_checkout_date(checkin: CheckIn) -> date:
    """Calcule la date de checkout estimée.

    Comme il n'y a pas de checkout_date par réservation (horaires fixes
    par appartement), on estime le départ comme :
        created_at + RESERVATION_LINK_VALIDITY_DAYS
    """
    return (checkin.created_at + timedelta(days=settings.RESERVATION_LINK_VALIDITY_DAYS)).date()


# ---------------------------------------------------------------------------
# Sending
# ---------------------------------------------------------------------------


def _send_reminder(
    db: Session,
    checkin: CheckIn,
    room: Room,
    reminder_type: ReminderType,
    today: date,
    template_params: dict | None = None,
) -> None:
    """Envoie un rappel de check-out et le log (idempotent via ReminderLog).

    Envoie SUR LES DEUX CANAUX : email (Resend) ET WhatsApp (Infobip),
    comme demandé par le client.
    """
    if _already_sent_today(db, checkin.id, reminder_type, today):
        return

    guest = db.query(Guest).filter(Guest.id == checkin.guest_id).first()
    if not guest:
        logger.info("Skipping reminder for checkin %s: guest record not found", checkin.id)
        return

    checkout_time = room.checkout_time or DEFAULT_CHECKOUT_SEND_TIME
    guest_name = guest.first_name or "Cher client"

    # ── 1. Envoyer par email (Resend) ──
    email_to = checkin.guest_email or guest.email
    if email_to:
        try:
            email_service.send_checkout_reminder_email(
                to_email=email_to,
                guest_name=guest_name,
                checkout_time=checkout_time,
                room_number=room.room_number,
                parking_info=room.parking_info or None,
                residence_name=None,
            )
            logger.info("Checkout reminder email sent for checkin %s", checkin.id)
        except Exception as email_err:
            logger.warning(
                "Email checkout reminder failed for checkin %s: %s — continuing with WhatsApp...",
                checkin.id, email_err,
            )

    # ── 2. Envoyer par WhatsApp (Infobip) ──
    params = {
        "guest_name": guest_name,
        "checkout_time": checkout_time,
        "room_number": room.room_number,
        "parking_info": room.parking_info or "",
        "residence_name": "",  # will be set below
    }
    if template_params:
        params.update(template_params)

    if guest.phone:
        try:
            thread = messaging_service.get_or_create_thread(
                db,
                residence_id=checkin.residence_id,
                guest_id=checkin.guest_id,
                channel=ThreadChannel.WHATSAPP,
                external_contact_id=guest.phone,
            )

            messaging_service.send_template_to_guest(
                db,
                residence_id=checkin.residence_id,
                thread_id=thread.id,
                template_name=CHECKOUT_TEMPLATE_NAME,
                parameters=params,
            )
            logger.info("Checkout reminder WhatsApp sent for checkin %s", checkin.id)
        except Exception as wa_err:
            logger.warning(
                "WhatsApp checkout reminder failed for checkin %s: %s",
                checkin.id, wa_err,
            )

    # Logguer le rappel (même si un canal a échoué — on évite les doublons)
    db.add(
        ReminderLog(
            residence_id=checkin.residence_id,
            check_in_id=checkin.id,
            reminder_type=reminder_type,
            reminder_date=today.isoformat(),
        )
    )
    db.commit()
    logger.info(
        "Checkout reminder %s sent for checkin %s (guest=%s)",
        reminder_type.value, checkin.id, guest.id,
    )


# ---------------------------------------------------------------------------
# Sweep
# ---------------------------------------------------------------------------


def _sweep_checkout(db: Session, now: datetime, today: date) -> None:
    """Trouve les réservations dont le checkout estimé est demain et envoie un rappel.

    Comme il n'y a pas de checkout_date par réservation, on utilise
    created_at + RESERVATION_LINK_VALIDITY_DAYS pour estimer la date de départ.

    Utilise l'heure de checkout de l'appartement pour cibler la bonne heure.
    Le sweep tourne toutes les 15 minutes, on matche dans une fenêtre de ±15 min.
    """
    # Date de checkout estimée = demain (ou selon LEAD_DAYS)
    target_date = today + timedelta(days=LEAD_DAYS)

    due_checkins = (
        db.query(CheckIn)
        .filter(
            CheckIn.status.in_([CheckInStatus.COMPLETED, CheckInStatus.SIGNED, CheckInStatus.IDENTITY_VERIFIED]),
        )
        .all()
    )

    if not due_checkins:
        return

    rooms_cache: dict[uuid.UUID, Room] = {}

    for checkin in due_checkins:
        # Calculer la date de checkout estimée pour cette réservation
        estimated_checkout = _estimated_checkout_date(checkin)
        if estimated_checkout != target_date:
            continue

        if _already_sent_today(db, checkin.id, ReminderType.CHECKOUT, today):
            continue

        room = rooms_cache.get(checkin.room_id)
        if room is None:
            room = db.query(Room).filter(Room.id == checkin.room_id).first()
            if not room:
                logger.warning("Room not found for checkin %s — skipping", checkin.id)
                continue
            rooms_cache[checkin.room_id] = room

        target_minutes = _target_minutes_from_time_str(room.checkout_time, DEFAULT_CHECKOUT_SEND_TIME)
        now_minutes = now.hour * 60 + now.minute

        # Envoyer dans une fenêtre de 15 minutes autour de l'heure cible
        if abs(now_minutes - target_minutes) <= 15:
            _send_reminder(db, checkin, room, ReminderType.CHECKOUT, today)


# ---------------------------------------------------------------------------
# Public entry point
# ---------------------------------------------------------------------------


def run_reminder_sweep() -> None:
    """Appelé par APScheduler toutes les 15 minutes.

    Ouvre sa propre session DB car il tourne en dehors du cycle normal
    requête/réponse (pas de ``Depends(get_db)``).

    Pour Salamanca : envoie les rappels de checkout la veille du départ
    estimé, via email ET WhatsApp.
    """
    db = SessionLocal()
    try:
        now = datetime.now(timezone.utc)
        today = now.date()

        _sweep_checkout(db, now, today)

    except Exception:
        logger.exception("Checkout reminder sweep failed")
    finally:
        db.close()
