"""Service de création et gestion des réservations (nouveau flux hôte).

Dans le contexte résidence meublée Salamanca, c'est l'hôte qui crée la
réservation depuis son dashboard (POST /reservations) — le guest ne fait que
recevoir un lien par email (Resend, canal principal) et l'ouvrir.

Ce service remplace l'ancien `start_checkin` déclenché par scan QR.

RÉFÉRENCE CLIENT (réponses Salamanca) :
- Canal principal = email via Resend (pas WhatsApp)
- guest_name + guest_email obligatoires
- Pas de dates de séjour par réservation (horaires fixes par appartement)
- Une seule pièce d'identité par réservation
- Lien valide durée fixe depuis created_at (RESERVATION_LINK_VALIDITY_DAYS)
"""

import logging
import secrets
import time
import uuid
from datetime import datetime, timedelta, timezone

from sqlalchemy.orm import Session

from app.core.config import settings
from app.models.checkin import CheckIn, CheckInStatus
from app.models.guest import Guest
from app.schemas.checkin import BookingCreateInput
from app.services import email_service

logger = logging.getLogger(__name__)

# Nombre de tentatives d'envoi d'email avant d'abandonner
_EMAIL_RETRY_COUNT = 2
_EMAIL_RETRY_DELAY_SECONDS = 0.5


def _send_email_with_retry(
    send_fn: callable,
    checkin_id: uuid.UUID,
    room_number: str,
    max_retries: int = _EMAIL_RETRY_COUNT,
) -> None:
    """Envoie un email avec tentatives de réessai en cas d'échec transitoire.

    Args:
        send_fn: Fonction sans argument qui exécute l'envoi.
        checkin_id: Identifiant de la réservation (pour logging).
        room_number: Numéro de l'appartement (pour logging).
        max_retries: Nombre de tentatives maximum (y compris la première).

    Raises:
        Exception: Si toutes les tentatives échouent.
    """
    last_error = None
    for attempt in range(1, max_retries + 1):
        try:
            send_fn()
            return  # Succès — on sort
        except Exception as e:
            last_error = e
            if attempt < max_retries:
                logger.warning(
                    "Email send attempt %d/%d failed for checkin=%s room=%s: %s — retrying...",
                    attempt, max_retries, checkin_id, room_number, e,
                )
                time.sleep(_EMAIL_RETRY_DELAY_SECONDS)
            else:
                logger.error(
                    "Email send failed after %d attempts for checkin=%s room=%s: %s",
                    max_retries, checkin_id, room_number, e,
                )
                raise  # Ré-émet la dernière exception

# Statuts qui représentent une réservation "active" sur un appartement.
# Une même room peut avoir plusieurs réservations COMPLETED dans le temps.
_BOOKING_ACTIVE_STATUSES = (
    CheckInStatus.PENDING,
    CheckInStatus.LINK_SENT,
    CheckInStatus.LINK_OPENED,
    CheckInStatus.IDENTITY_VERIFIED,
    CheckInStatus.SIGNED,
)


class DuplicateBookingError(Exception):
    """Une réservation active existe déjà sur cet appartement dans la fenêtre de validité."""


class BookingNotFoundError(Exception):
    """Réservation introuvable."""


class BookingLinkExpiredError(Exception):
    """Le lien de la réservation a expiré."""


class BookingSendError(Exception):
    """Échec de l'envoi de l'email (canal principal)."""


def _split_guest_name(full_name: str) -> tuple[str, str | None]:
    """Split 'Jean Dupont' → ('Jean', 'Dupont'), 'Jean' → ('Jean', None)."""
    parts = full_name.strip().rsplit(" ", 1)
    return (parts[0], parts[1]) if len(parts) > 1 else (parts[0], None)


def _reconcile_stay_fields(checkin: "CheckIn", explicit: frozenset[str] = frozenset()) -> None:
    """Rend stay_duration / checkin_date / checkout_date cohérents.

    - Arrivée + départ présents → la durée est déduite des dates (sauf si
      ``stay_duration`` a été fourni explicitement dans cette opération).
    - Arrivée + durée présents sans départ → le départ est calculé (sauf si
      ``checkout_date`` a été fourni explicitement).

    ``explicit`` contient les champs que l'appelant a réellement fournis
    (ex. les clés d'un payload ``exclude_unset``) : on ne dérive jamais par
    dessus une valeur explicitement fournie — y compris un `None` qui efface.
    """
    if "stay_duration" not in explicit and checkin.checkin_date and checkin.checkout_date:
        duration = (checkin.checkout_date - checkin.checkin_date).days
        if duration > 0:
            checkin.stay_duration = duration
    if "checkout_date" not in explicit and checkin.checkin_date and checkin.stay_duration and not checkin.checkout_date:
        checkin.checkout_date = checkin.checkin_date + timedelta(days=checkin.stay_duration)


# ---- Utilitaires de vérification de conflit ----

# Durée de la fenêtre glissante pour le conflit de réservation.
# On utilise la même durée que la validité du lien, mais on pourrait
# la rendre indépendante si besoin.
_VALIDITY_WINDOW = timedelta(days=settings.RESERVATION_LINK_VALIDITY_DAYS)


def has_conflicting_booking(
    db: Session,
    residence_id: uuid.UUID,
    room_id: uuid.UUID,
    exclude_booking_id: uuid.UUID | None = None,
) -> CheckIn | None:
    """Vérifie s'il existe une réservation active sur un appartement.

    Comme il n'y a pas de dates de séjour par réservation, on utilise une
    fenêtre de temps glissante : toute réservation active créée dans les
    ``RESERVATION_LINK_VALIDITY_DAYS`` jours est considérée comme conflictuelle.

    Ça évite de créer deux réservations pour le même appartement pendant
    une période où le premier client est toujours susceptible d'utiliser
    le logement. Après expiration de la fenêtre, le prochain client peut
    réserver normalement.
    """
    cutoff = datetime.now(timezone.utc) - _VALIDITY_WINDOW

    query = db.query(CheckIn).filter(
        CheckIn.residence_id == residence_id,
        CheckIn.room_id == room_id,
        CheckIn.status.in_(_BOOKING_ACTIVE_STATUSES),
        CheckIn.created_at >= cutoff,
    )
    if exclude_booking_id:
        query = query.filter(CheckIn.id != exclude_booking_id)
    return query.first()


def is_booking_link_expired(checkin: CheckIn) -> bool:
    """Vérifie si le lien de la réservation a expiré.

    Logique Salamanca (horaires fixes, pas de dates de séjour) :
    - Une réservation COMPLETED n'expire jamais (le client peut reconsulter
      ses infos — wifi, adresse, code)
    - Sinon : le lien expire ``RESERVATION_LINK_VALIDITY_DAYS`` jours
      après sa création
    - Une réservation CANCELLED est toujours expirée
    """
    if checkin.status in (CheckInStatus.COMPLETED, CheckInStatus.CANCELLED):
        return False if checkin.status == CheckInStatus.COMPLETED else True

    now = datetime.now(timezone.utc)
    created_at = checkin.created_at
    # SQLite (et certains drivers) renvoient un datetime "naïf" même pour
    # DateTime(timezone=True) — normaliser pour éviter un TypeError lors de
    # la soustraction avec `now` (qui est timezone-aware).
    if created_at.tzinfo is None:
        created_at = created_at.replace(tzinfo=timezone.utc)
    age = now - created_at
    return age > _VALIDITY_WINDOW


def _generate_link_token(length: int = 24) -> str:
    """Génère un token unique et non-guessable pour le lien client."""
    return secrets.token_urlsafe(length)


# ---- Fonction principale : création de réservation ----


def create_booking(
    db: Session,
    residence_id: uuid.UUID,
    staff_id: uuid.UUID | None,
    payload: BookingCreateInput,
) -> CheckIn:
    """Crée une réservation déclenchée par l'hôte.

    Dans une seule opération :
    1. Vérifie les conflits de réservation (fenêtre glissante)
    2. Crée ou réutilise le Guest
    3. Crée le CheckIn avec les infos fournies par l'hôte
    4. Génère un link_token unique pour le lien client
    5. Envoie le lien par EMAIL via Resend (canal principal)

    Returns:
        Le CheckIn créé (statut LINK_SENT ou PENDING selon l'envoi email).
    """
    # 1. Vérifier les conflits (fenêtre glissante, pas de dates)
    conflicting = has_conflicting_booking(
        db, residence_id, payload.room_id,
    )
    if conflicting:
        msg = "L'appartement a déjà une réservation active en cours"
        raise DuplicateBookingError(msg)

    # 2. Créer ou réutiliser le guest (par téléphone)
    guest = (
        db.query(Guest)
        .filter(Guest.residence_id == residence_id, Guest.phone == payload.guest_phone)
        .first()
    )
    if not guest:
        _first_name, _last_name = _split_guest_name(payload.guest_name)
        guest = Guest(
            residence_id=residence_id,
            phone=payload.guest_phone,
            email=payload.guest_email,
            first_name=_first_name,
            last_name=_last_name,
        )
        db.add(guest)
        db.flush()
    else:
        # Mettre à jour les infos si fournies
        if payload.guest_email and not guest.email:
            guest.email = payload.guest_email
        if payload.guest_name and not guest.first_name:
            _first_name, _last_name = _split_guest_name(payload.guest_name)
            guest.first_name = _first_name
            guest.last_name = _last_name

    # 3. Créer le CheckIn (réservation)
    link_token = _generate_link_token()
    checkin = CheckIn(
        residence_id=residence_id,
        room_id=payload.room_id,
        guest_id=guest.id,
        created_by_staff_id=staff_id,
        number_of_guests=payload.number_of_guests,
        status=CheckInStatus.PENDING,
        access_code=payload.access_code,
        guest_phone=payload.guest_phone,
        guest_email=payload.guest_email,
        link_token=link_token,
        stay_duration=payload.stay_duration,
        checkin_date=payload.checkin_date,
        checkout_date=payload.checkout_date,
    )
    # Dates et durée peuvent se déduire l'une de l'autre quand un côté manque
    _reconcile_stay_fields(checkin)
    db.add(checkin)
    db.flush()

    # 4. Envoyer le lien par EMAIL (canal principal — Resend) avec retry
    try:
        _send_email_with_retry(
            lambda: _send_booking_link_email(db, checkin, guest),
            checkin.id,
            str(payload.room_id),
        )
        checkin.status = CheckInStatus.LINK_SENT
        checkin.sent_at = datetime.now(timezone.utc)
        checkin.delivery_status = "email_sent"
    except Exception as email_err:
        logger.warning(
            "Email failed for checkin=%s room=%s: %s",
            checkin.id, payload.room_id, email_err,
        )
        checkin.status = CheckInStatus.LINK_FAILED
        checkin.delivery_status = "email_failed"

    db.commit()
    db.refresh(checkin)
    return checkin


def _send_booking_link_email(
    db: Session,
    checkin: CheckIn,
    guest: Guest,
) -> None:
    """Envoie le lien de réservation par EMAIL via Resend (canal principal).

    L'email est le canal choisi par le client (cf. réponses Salamanca §7).
    Contient le lien sécurisé, le nom de l'appartement, et les infos de
    base. Le code d'accès n'est PAS inclus dans l'email car le client
    veut qu'il soit visible seulement après scan de la pièce d'identité
    sur la page d'accueil (réponse Salamanca §5).
    """
    email_to = checkin.guest_email or guest.email
    if not email_to:
        raise BookingSendError("Guest has no email address")

    booking_url = f"{settings.FRONTEND_URL}/r/{checkin.link_token}"
    guest_name = guest.first_name or "Cher voyageur"

    email_service.send_booking_link_email(
        to_email=email_to,
        booking_url=booking_url,
        guest_name=guest_name,
        residence_name=None,  # will use default from settings
        access_code=None,  # access code is hidden until ID verification on the client page
        lang=checkin.language,  # None → français (le guest n'a pas encore choisi)
    )

    logger.info(
        "Booking link email sent for checkin=%s to %s",
        checkin.id, email_to,
    )


# ---- Cycle de vie : renvoyer, modifier, annuler ----


def resend_booking_link(
    db: Session,
    residence_id: uuid.UUID,
    booking_id: uuid.UUID,
) -> CheckIn:
    """Renvoyer le lien de réservation par email (Resend).

    Utile si le client n'a pas reçu l'email (spam, mauvaise adresse, etc.).
    """
    checkin = db.query(CheckIn).filter(
        CheckIn.id == booking_id,
        CheckIn.residence_id == residence_id,
    ).first()
    if not checkin:
        raise BookingNotFoundError("Réservation introuvable")

    if checkin.status == CheckInStatus.CANCELLED:
        raise ValueError("Impossible de renvoyer le lien d'une réservation annulée")

    if checkin.status == CheckInStatus.COMPLETED:
        raise ValueError("Réservation déjà complétée")

    guest = db.query(Guest).filter(Guest.id == checkin.guest_id).first()
    if not guest:
        raise BookingNotFoundError("Client introuvable")

    # Ré-envoyer par email (avec retry)
    try:
        _send_email_with_retry(
            lambda: _send_booking_link_email(db, checkin, guest),
            checkin.id,
            str(checkin.room_id),
        )
        checkin.status = CheckInStatus.LINK_SENT
        checkin.sent_at = datetime.now(timezone.utc)
        checkin.delivery_status = "email_resent"
    except Exception as e:
        checkin.status = CheckInStatus.LINK_FAILED
        checkin.delivery_status = "email_failed"
        db.commit()
        raise BookingSendError(f"L'envoi par email a échoué : {e}") from e

    db.commit()
    db.refresh(checkin)
    return checkin


def update_booking(
    db: Session,
    residence_id: uuid.UUID,
    booking_id: uuid.UUID,
    updates: dict,
) -> CheckIn:
    """Modifier une réservation existante (avant complétion).

    ``updates`` provient de ``payload.model_dump(exclude_unset=True)`` :
    seuls les champs réellement fournis sont appliqués. Les champs
    effaçables (checkin_date, checkout_date, stay_duration) acceptent un
    ``None`` explicite qui les efface ; les autres champs ignorent ``None``.
    """
    checkin = db.query(CheckIn).filter(
        CheckIn.id == booking_id,
        CheckIn.residence_id == residence_id,
    ).first()
    if not checkin:
        raise BookingNotFoundError("Réservation introuvable")

    if checkin.status in (CheckInStatus.COMPLETED, CheckInStatus.CANCELLED):
        raise ValueError("Impossible de modifier une réservation terminée ou annulée")

    # Champs "flat" appliqués au CheckIn (None non fourni → ignoré)
    for field in ("guest_phone", "guest_email", "access_code", "number_of_guests"):
        if field in updates and updates[field] is not None:
            setattr(checkin, field, updates[field])

    # Champs effaçables : une valeur None explicite efface le champ
    for field in ("stay_duration", "checkin_date", "checkout_date"):
        if field in updates:
            setattr(checkin, field, updates[field])

    # Champs reflétés aussi sur le Guest (prénom/nom, téléphone, email)
    if {"guest_name", "guest_phone", "guest_email"} & updates.keys():
        guest = db.query(Guest).filter(Guest.id == checkin.guest_id).first()
        if guest:
            if updates.get("guest_name") is not None:
                _first_name, _last_name = _split_guest_name(updates["guest_name"])
                guest.first_name = _first_name
                guest.last_name = _last_name
            if updates.get("guest_phone") is not None:
                guest.phone = updates["guest_phone"]
            if updates.get("guest_email") is not None:
                guest.email = updates["guest_email"]

    _reconcile_stay_fields(checkin, explicit=frozenset(updates.keys()))

    db.commit()
    db.refresh(checkin)
    return checkin


def cancel_booking(
    db: Session,
    residence_id: uuid.UUID,
    booking_id: uuid.UUID,
) -> CheckIn:
    """Annuler une réservation et invalider son lien."""
    checkin = db.query(CheckIn).filter(
        CheckIn.id == booking_id,
        CheckIn.residence_id == residence_id,
    ).first()
    if not checkin:
        raise BookingNotFoundError("Réservation introuvable")

    if checkin.status == CheckInStatus.COMPLETED:
        raise ValueError("Impossible d'annuler une réservation déjà complétée")

    checkin.status = CheckInStatus.CANCELLED
    checkin.link_token = None  # invalide le lien
    db.commit()
    db.refresh(checkin)
    return checkin


def get_booking_for_guest(
    db: Session,
    link_token: str,
) -> CheckIn | None:
    """Récupère une réservation par son link_token (page client publique)."""
    checkin = (
        db.query(CheckIn)
        .filter(CheckIn.link_token == link_token)
        .first()
    )
    if not checkin:
        return None
    if is_booking_link_expired(checkin):
        return None
    return checkin
