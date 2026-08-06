"""Service de création et gestion des réservations (nouveau flux hôte).

Dans le contexte résidence meublée Salamanca, c'est l'hôte qui crée la
réservation depuis son dashboard (POST /reservations) — le guest reçoit un
lien sécurisé par WHATSAPP (Infobip, canal principal) avec repli email
(Resend), et l'ouvre.

Ce service remplace l'ancien `start_checkin` déclenché par scan QR.

RÉFÉRENCE CLIENT (réponses Salamanca) :
- Canal principal = WhatsApp via Infobip (repli automatique : email via Resend)
- guest_name obligatoire ; guest_email optionnel (repli)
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
from starlette.background import BackgroundTasks

from app.core.config import settings
from app.models.checkin import CheckIn, CheckInStatus
from app.models.guest import Guest
from app.models.room import Room
from app.schemas.checkin import BookingCreateInput
from app.services import email_service, messaging_service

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


def _send_whatsapp_with_retry(
    send_fn: callable,
    checkin_id: uuid.UUID,
    max_retries: int = _EMAIL_RETRY_COUNT,
) -> dict:
    """Envoie WhatsApp avec tentatives de réessai (miroir de
    ``_send_email_with_retry``) en cas d'échec transitoire d'Infobip.

    Renvoie la réponse du provider (``{"message_id", "status"}``).

    Raises:
        Exception: Si toutes les tentatives échouent (→ repli email).
    """
    last_error = None
    for attempt in range(1, max_retries + 1):
        try:
            return send_fn()
        except Exception as e:
            last_error = e
            if attempt < max_retries:
                logger.warning(
                    "WhatsApp send attempt %d/%d failed for checkin=%s: %s — retrying...",
                    attempt, max_retries, checkin_id, e,
                )
                time.sleep(_EMAIL_RETRY_DELAY_SECONDS)
            else:
                logger.error(
                    "WhatsApp send failed after %d attempts for checkin=%s: %s",
                    max_retries, checkin_id, e,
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
    """Échec de l'envoi du lien (WhatsApp + repli email)."""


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
    background: BackgroundTasks | None = None,
    room: Room | None = None,
) -> CheckIn:
    """Crée une réservation déclenchée par l'hôte.

    Dans une seule opération :
    1. Vérifie les conflits de réservation (fenêtre glissante)
    2. Crée ou réutilise le Guest
    3. Crée le CheckIn avec les infos fournies par l'hôte
    4. Génère un link_token unique pour le lien client
    5. Envoie le lien par WHATSAPP via Infobip (canal principal), repli email

    ``background`` : si fourni (FastAPI BackgroundTasks), l'envoi du lien est
    DÉPORTÉ après la réponse HTTP — le POST /reservations répond en ~100 ms au
    lieu d'attendre l'appel réseau Infobip (0,5-2 s). Le statut est posé
    optimiste (LINK_SENT — le lien est valide dès maintenant) ; la tâche de
    fond ``_send_booking_link_background`` posera ``delivery_status`` et
    basculera en LINK_FAILED si WhatsApp ET le repli email échouent tous les
    deux. Si ``background`` est None (défaut, tests), l'envoi reste synchrone
    (comportement historique).

    Returns:
        Le CheckIn créé (statut LINK_SENT, ou LINK_FAILED si l'envoi synchrone échoue).
    """
    # 0. Verrou anti-course (TOCTOU) : on verrouille la ligne Room en écriture
    #    (SELECT ... FOR UPDATE) AVANT la vérification de conflit. Deux POST
    #    /reservations quasi simultanés pour le même appartement se sérialisent
    #    ici : le second attend le commit du premier, puis la vérification de
    #    conflit voit la réservation fraîchement créée → DuplicateBookingError
    #    propre, au lieu d'une double réservation active sur le même logement.
    #    SQLite (tests) ignore FOR UPDATE → aucun impact sur la suite.
    #
    #    Si ``room`` est fourni (endpoint HTTP), il est DÉJÀ verrouillé par
    #    l'endpoint (SELECT ... FOR UPDATE avec filtre is_active) — on évite
    #    une seconde requête (~80 ms) en le réutilisant.
    if room is None:
        room_row = (
            db.query(Room)
            .filter(Room.id == payload.room_id)
            .with_for_update()
            .first()
        )
        if room_row is None:
            raise ValueError("Appartement introuvable")
    else:
        room_row = room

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
        # Guest réutilisé par téléphone : la réservation fait autorité sur
        # l'identité actuelle du client. Sans cette synchro, un hôte qui
        # rebooke un téléphone existant pour UNE AUTRE personne verrait le
        # message WhatsApp et le portail d'identité (nom réservé) utiliser
        # le nom périmé du premier booking → blocage à tort à l'étape 409.
        if payload.guest_name:
            _first_name, _last_name = _split_guest_name(payload.guest_name)
            guest.first_name = _first_name
            guest.last_name = _last_name
        if payload.guest_email:
            guest.email = payload.guest_email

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

    # 4. Envoyer le lien — WhatsApp (Infobip) en principal, email (Resend) en repli.
    #    Différé en arrière-plan si ``background`` est fourni (POST rapide).
    if background is not None:
        checkin.status = CheckInStatus.LINK_SENT  # optimiste : le lien est valide dès maintenant
        background.add_task(_send_booking_link_background, checkin.id)
    else:
        try:
            _send_booking_link(db, checkin, guest)
            checkin.status = CheckInStatus.LINK_SENT
            checkin.sent_at = datetime.now(timezone.utc)
        except Exception as send_err:
            logger.error(
                "Booking link send failed (WhatsApp + repli email) for checkin=%s room=%s: %s",
                checkin.id, payload.room_id, send_err,
            )
            checkin.status = CheckInStatus.LINK_FAILED
            checkin.delivery_status = checkin.delivery_status or "email_failed"

    db.commit()
    # Pas de db.refresh : expire_on_commit=False (db/session.py) garde les
    # valeurs en mémoire — un refresh ouvrirait une 2e transaction (~240 ms sur
    # le pooler) pour des valeurs déjà connues (id, status, created_at…).
    return checkin


def _send_booking_link_background(checkin_id: uuid.UUID) -> None:
    """Envoie le lien de réservation en tâche de fond, APRÈS la réponse HTTP.

    La session de la requête (``get_db``) est fermée quand la réponse part —
    la tâche ouvre donc sa PROPRE session (``SessionLocal``) et recharge la
    réservation. Pose ``delivery_status`` (whatsapp_sent / email_sent / ...)
    et bascule en LINK_FAILED si les deux canaux échouent.

    Les tests n'exercent pas ce chemin (ils appellent ``create_booking`` sans
    ``background``) ; en production PostgreSQL, une nouvelle session dans un
    worker uvicorn est sans risque (pool partagé).
    """
    from app.db.session import SessionLocal

    db = SessionLocal()
    try:
        checkin = db.query(CheckIn).filter(CheckIn.id == checkin_id).first()
        if checkin is None:
            logger.warning("Background link send: checkin %s introuvable", checkin_id)
            return
        guest = db.query(Guest).filter(Guest.id == checkin.guest_id).first()
        try:
            _send_booking_link(db, checkin, guest)
            checkin.status = CheckInStatus.LINK_SENT
            checkin.sent_at = datetime.now(timezone.utc)
        except Exception as send_err:
            logger.error(
                "Booking link send failed in background for checkin=%s room=%s: %s",
                checkin.id, checkin.room_id, send_err,
            )
            checkin.status = CheckInStatus.LINK_FAILED
            checkin.delivery_status = checkin.delivery_status or "email_failed"
        db.commit()
    except Exception:
        logger.exception("Background link send crashed for checkin=%s", checkin_id)
    finally:
        db.close()


def _send_booking_link_email(
    db: Session,
    checkin: CheckIn,
    guest: Guest,
) -> None:
    """Envoie le lien de réservation par EMAIL via Resend (REPLI automatique).

    L'email est le repli : utilisé uniquement si l'envoi WhatsApp (Infobip,
    canal principal) échoue ou si Infobip n'est pas configuré. Contient le
    lien sécurisé. Le code d'accès n'est PAS inclus car il doit rester
    visible seulement après vérification d'identité sur la page client.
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


def _send_booking_link(
    db: Session,
    checkin: CheckIn,
    guest: Guest,
    resent: bool = False,
) -> None:
    """Envoie le lien de réservation au client.

    Canal principal : WhatsApp via Infobip. Repli : email via Resend.
    Si WhatsApp échoue (ou si Infobip n'est pas configuré), on retombe sur
    l'email pour que le client reçoive TOUJOURS son lien. Pose
    ``checkin.delivery_status`` et lève seulement si LES DEUX canaux échouent.
    """
    booking_url = f"{settings.FRONTEND_URL}/r/{checkin.link_token}"
    whatsapp_status = "whatsapp_resent" if resent else "whatsapp_sent"
    email_status = "email_resent" if resent else "email_sent"

    # 1. Canal principal : WhatsApp (Infobip)
    if messaging_service.is_whatsapp_configured():
        try:
            _send_whatsapp_with_retry(
                lambda: messaging_service.send_booking_link_whatsapp(
                    to_phone=checkin.guest_phone or (guest.phone or ""),
                    guest_name=guest.first_name or "Cher voyageur",
                    booking_url=booking_url,
                    residence_name=None,
                    # Langue du template = INFOBIP_BOOKING_TEMPLATE_LANG (config),
                    # pas checkin.language (qui ne pilote que l'email + la page).
                ),
                checkin.id,
            )
            checkin.delivery_status = whatsapp_status
            return
        except messaging_service.MessagingError as e:
            logger.warning(
                "WhatsApp send failed for checkin=%s room=%s: %s — repli email",
                checkin.id, checkin.room_id, e,
            )
    else:
        logger.warning(
            "Infobip/WhatsApp non configuré pour checkin=%s — repli email",
            checkin.id,
        )

    # 2. Repli : email (Resend)
    try:
        _send_email_with_retry(
            lambda: _send_booking_link_email(db, checkin, guest),
            checkin.id,
            str(checkin.room_id),
        )
        checkin.delivery_status = email_status
    except Exception:
        checkin.delivery_status = "email_failed"
        raise


# ---- Cycle de vie : renvoyer, modifier, annuler ----


def resend_booking_link(
    db: Session,
    residence_id: uuid.UUID,
    booking_id: uuid.UUID,
) -> CheckIn:
    """Renvoyer le lien de réservation (WhatsApp en principal, email en repli).

    Utile si le client n'a pas reçu le lien (WhatsApp/email perdu, etc.).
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

    # Ré-envoyer — WhatsApp (Infobip) en principal, email (Resend) en repli
    try:
        _send_booking_link(db, checkin, guest, resent=True)
        checkin.status = CheckInStatus.LINK_SENT
        checkin.sent_at = datetime.now(timezone.utc)
    except Exception as e:
        checkin.status = CheckInStatus.LINK_FAILED
        checkin.delivery_status = checkin.delivery_status or "email_failed"
        db.commit()
        raise BookingSendError(f"L'envoi du lien a échoué (WhatsApp + email) : {e}") from e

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
