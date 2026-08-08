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

from fastapi import BackgroundTasks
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
from app.services.ocr_utils import _MAX_NORMALISED_DISTANCE_RATIO, levenshtein

logger = logging.getLogger(__name__)


class CheckInExpiredError(Exception):
    """Raised when a checkin link has expired."""


def is_checkin_expired(checkin: CheckIn) -> bool:
    """Délègue à la logique d'expiration centralisée dans booking_service."""
    return is_booking_link_expired(checkin)


# ---------------------------------------------------------------------------
#  Identity document
# ---------------------------------------------------------------------------


_ALLOWED_UPLOAD_STATUSES = {CheckInStatus.LINK_SENT, CheckInStatus.LINK_OPENED, CheckInStatus.PENDING}


def attach_identity_document(
    db: Session,
    residence_id: uuid.UUID,
    checkin_id: uuid.UUID,
    document_type: DocumentType,
    image_bytes: bytes,
    ocr_result: dict,
    capture_quality: dict | None = None,
    side: str = "front",
) -> IdentityDocument:
    """Attache une pièce d'identité à une réservation.

    Supporte le recto/verso : le paramètre ``side`` (``"front"`` ou ``"back"``)
    permet de capturer les deux faces. Au maximum deux documents par
    réservation (un recto, un verso). Si la même face est re-téléchargée,
    l'ancienne image est remplacée.

    Status guard : n'autorise l'upload que si le statut est LINK_SENT,
    LINK_OPENED ou PENDING — pas de modification une fois la vérification
    d'identité faite (Sécurité §4.2).
    """
    checkin = db.query(CheckIn).filter(CheckIn.id == checkin_id, CheckIn.residence_id == residence_id).first()
    if checkin and is_checkin_expired(checkin):
        raise CheckInExpiredError("This check-in link has expired — please request a new link from the residence")
    if checkin and checkin.status not in _ALLOWED_UPLOAD_STATUSES:
        raise ValueError(
            f"Cannot upload identity document when status is '{checkin.status.value}' — "
            "identity was already verified or the booking is completed/cancelled"
        )

    image_path = storage_service.upload_identity_image(residence_id, checkin_id, image_bytes, side=side)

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

    # Nettoyer l'ancien document pour la même face (anti-accumulation d'orphelins)
    existing_doc = (
        db.query(IdentityDocument)
        .filter(
            IdentityDocument.check_in_id == checkin_id,
            IdentityDocument.side == side,
        )
        .first()
    )
    if existing_doc:
        # Supprimer l'ancienne image du storage (best-effort, ne pas bloquer)
        try:
            storage_service.delete_identity_image(settings.SUPABASE_BUCKET_IDENTITY, existing_doc.image_path)
        except Exception:
            logger.warning("Could not delete old identity image for checkin=%s side=%s", checkin_id, side)
        db.delete(existing_doc)
        db.flush()

    doc = IdentityDocument(
        residence_id=residence_id,
        check_in_id=checkin_id,
        document_type=document_type,
        side=side,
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


class IdentityNameMismatchError(Exception):
    """La carte scannée porte un nom qui ne correspond pas au voyageur réservé.

    Levée par ``confirm_identity`` quand l'OCR (ou à défaut la saisie) lit un
    nom manifestement différent du nom saisi par l'hôte à la création de la
    réservation. L'identité n'est alors PAS vérifiée : le voyageur doit
    scanner sa propre carte (ou l'hôte corriger le nom de la réservation).
    """


class IdentityDocumentRequiredError(Exception):
    """Aucune pièce d'identité n'a été scannée alors que l'appartement
    l'exige (``requires_identity_scan``).

    Levée par ``confirm_identity`` quand ``docs`` est vide sur un appartement
    qui requiert un scan. Sans cette garde, le statut passerait à
    ``IDENTITY_VERIFIED`` et le code d'accès serait dévoilé à quelqu'un qui
    n'a jamais présenté sa carte — le portail « nom réservé » serait
    contourné (on ne peut confronter une carte qui n'existe pas).
    """


# Titres civils qu'un hôte peut avoir saisis avec le nom ("M. Dupont").
# Si le champ réservé se normalise en l'un d'eux, il n'apporte aucune
# information de comparaison et est ignoré.
_CIVIL_TITLES = {"m", "mr", "mrs", "ms", "mme", "mm", "dr"}

# Particules fréquentes des noms marocains (arabes/berbères). Leur présence,
# leur absence ou leur découpe varie d'une saisie à l'autre : « Ben Ali »,
# « BENALI », « BEN-ALI » désignent la même famille. On découpe ces particules
# de façon SYMÉTRIQUE (réservé ET scanné) pour que les mots se comparent à
# l'identique. Une particule seule n'est jamais un motif de BLOCAGE
# (« El Amrani » == « Amrani ») — elle reste un drapeau pour l'hôte.
# Triées de la plus longue à la plus courte pour que « abdel » gagne sur
# « abd » dans « ABDELLAH ».
_ARABIC_NAME_PARTICLES = ("abdel", "ben", "bin", "abd", "el", "al", "ou")


def _split_arabic_particles(token: str) -> list[str]:
    """Découpe une particule en tête de mot (« benali » → « ben », « ali »).

    Symétrique des deux côtés : une fausse découpe est inoffensive puisque les
    deux côtés sont découpés pareil. Un reste de moins de 3 lettres n'est pas
    découpé, pour ne pas casser des mots courts (« ali », « oui »…).
    """
    for particle in _ARABIC_NAME_PARTICLES:
        if token.startswith(particle) and len(token) - len(particle) >= 3:
            return [particle, token[len(particle) :]]
    return [token]


def _normalise_name(value: str | None) -> str:
    """Normalise un nom pour la comparaison et neutralise un titre seul."""
    norm = _normalize_for_compare(value)
    return "" if norm in _CIVIL_TITLES else norm


def _name_to_tokens(value: str | None) -> list[str]:
    """Découpe un nom en mots normalisés (minuscules, sans accents).

    Garde les frontières de mots : « Jean Pierre » → ["jean", "pierre"]
    (contrairement à ``_normalise_name`` qui écrase tout en une chaîne).
    Les titres civils (« M. », « Mme ») sont écartés.
    """
    if not value:
        return []
    tokens: list[str] = []
    for word in value.split():
        norm = _normalize_for_compare(word)
        if norm and norm not in _CIVIL_TITLES:
            tokens.extend(_split_arabic_particles(norm))
    return tokens


def _token_ratio(token: str, candidates: list[str]) -> float:
    """Ratio de distance normalisée d'un mot vers son meilleur candidat.

    1.0 si aucun candidat (le mot est sans contrepartie → inexpliqué).
    """
    if not candidates:
        return 1.0
    return min(levenshtein(token, c) / max(len(token), len(c)) for c in candidates)


def _compare_name_field(source_tokens: list[str], booked_tokens: list[str], field: str) -> tuple[str, str | None]:
    """Compare un ensemble de mots d'un nom (le nom complet, quel que soit le
    découpage prénom/nom) mot par mot.

    Tolère une petite typo (≤ ``_MAX_NORMALISED_DISTANCE_RATIO``) et un nom
    composé découpé autrement. Un écart net des DEUX côtés → blocage ; un mot
    en plus ou en moins d'un seul côté (prénom composé, lecture partielle)
    → drapeau.
    """
    if not booked_tokens or not source_tokens:
        return ("ok", None)  # pas de référence réservée ou rien de lu/saisi
    unmatched = [t for t in source_tokens if _token_ratio(t, booked_tokens) > _MAX_NORMALISED_DISTANCE_RATIO]
    booked_unmatched = [t for t in booked_tokens if _token_ratio(t, source_tokens) > _MAX_NORMALISED_DISTANCE_RATIO]
    if unmatched and booked_unmatched:
        return ("block", field)
    if (
        not unmatched
        and not booked_unmatched
        and len(source_tokens) == len(booked_tokens)
        and all(_token_ratio(t, booked_tokens) == 0 for t in source_tokens)
    ):
        return ("ok", None)
    return ("flag", None)


def _evaluate_booked_name_gate(
    booked_first: str | None,
    booked_last: str | None,
    ocr_first: str | None,
    ocr_last: str | None,
    payload_first: str | None,
    payload_last: str | None,
) -> tuple[str, str | None]:
    """Compare le nom réservé par l'hôte à la carte scannée.

    L'OCR (lecture du document physique) est la référence prioritaire ; si un
    champ n'a pas été lu, on retombe sur la saisie du voyageur (payload).

    Le nom réservé est confronté comme UN SEUL ensemble de mots, quel que soit
    son découpage prénom/nom : à la réservation le nom complet peut vivre dans
    un seul champ (``guest.last_name`` reste vide), et l'OCR lit la carte avec
    un découpage qui n'est pas garanti d'être le même. Distinguer prénom/nom
    côté réservé faisait tomber la comparaison dans une branche partielle qui
    drapeau un nom pourtant identique (le prénom scanné comparé au nom complet
    réservé). On compare donc toujours TOUS les mots des deux côtés.

    Renvoie ``("ok"|"flag"|"block", champ)`` :
      - ``ok``    → tous les mots du nom scanné sont couverts par le réservé
      - ``flag``  → écart faible (≤ ``_MAX_NORMALISED_DISTANCE_RATIO``) — typo
        OCR probable, ou nom composé lu en partie / avec un prénom en plus ou
        en moins → confirme mais signale au host
      - ``block`` → la carte n'est pas celle du voyageur réservé (écart net
        des deux côtés, ou nom de famille scanné absent du réservé)

    Les noms composés sont tolérés quel que soit le découpage OU l'ordre :
    « Mohamed El Amrani » réservé et « MOHAMED EL AMRANI » comme
    « EL AMRANI MOHAMED » lus désignent la même personne.
    """
    booked_first_norm = _normalise_name(booked_first)
    booked_last_norm = _normalise_name(booked_last)
    src_first = ocr_first if ocr_first else payload_first
    src_last = ocr_last if ocr_last else payload_last

    if not booked_first_norm and not booked_last_norm:
        return ("ok", None)  # aucune référence réservée

    # TOUS les mots réservés + TOUS les mots scannés — peu importe le
    # découpage prénom/nom de part et d'autre.
    booked_tokens = _name_to_tokens(booked_first) + _name_to_tokens(booked_last)
    src_tokens = _name_to_tokens(src_first) + _name_to_tokens(src_last)

    if not booked_tokens or not src_tokens:
        return ("ok", None)  # référence réservée ou lecture vide → rien à confronter

    # Nom de famille EXPLICITEMENT réservé → discriminant : un mot de la
    # famille scannée absent du nom complet réservé = autre famille, blocage.
    # (Le prénom est moins discriminant : un prénom composé lu en plus ou en
    # moins ne bloque pas — drapeau. Quand le nom complet vit dans un seul
    # champ, on ne peut pas isoler la famille → la comparaison d'ensemble
    # ci-dessous reste discriminante sur l'écart net des DEUX côtés.)
    if booked_last_norm:
        for t in _name_to_tokens(src_last):
            if t in _ARABIC_NAME_PARTICLES:
                continue  # particule seule : jamais un motif de blocage
            if _token_ratio(t, booked_tokens) > _MAX_NORMALISED_DISTANCE_RATIO:
                return ("block", "full_name")

    return _compare_name_field(src_tokens, booked_tokens, "full_name")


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
        raise CheckInExpiredError("This check-in link has expired — please request a new link from the residence")

    # Status guard : ne pas rétrograder un booking déjà COMPLETED ou SIGNED
    if checkin.status not in (CheckInStatus.LINK_SENT, CheckInStatus.LINK_OPENED, CheckInStatus.PENDING):
        raise ValueError(
            f"Cannot confirm identity when status is '{checkin.status.value}' — "
            "identity was already verified or the booking is completed/cancelled"
        )

    guest = db.query(Guest).filter(Guest.id == checkin.guest_id).first()
    # Référence du nom réservé par l'hôte — capturée AVANT toute mutation,
    # elle sert de porte d'entrée de sécurité face à la carte scannée.
    booked_first = guest.first_name if guest else None
    booked_last = guest.last_name if guest else None

    # Fusionner les parsed_fields de toutes les faces (recto + verso) pour
    # la comparaison : le verso (MRZ) est prioritaire pour les champs
    # document_number et expiration_date, le recto pour les noms.
    docs = (
        db.query(IdentityDocument)
        .filter(IdentityDocument.check_in_id == checkin_id)
        .order_by(IdentityDocument.created_at.asc())
        .all()
    )
    # L'appartement peut exiger un scan d'identité (ou non) — sert de garde
    # quand aucune pièce n'a été scannée.
    room = db.query(Room).filter(Room.id == checkin.room_id).first()
    merged_parsed: dict = {}
    for d in docs:
        if d.parsed_fields:
            if d.side == "back":
                # Le verso (MRZ) écrase les champs document_number, expiration_date
                for key in ("document_number", "expiration_date", "mrz_found", "mrz_valid", "confidence"):
                    if d.parsed_fields.get(key):
                        merged_parsed[key] = d.parsed_fields[key]
                if d.parsed_fields.get("nationality"):
                    merged_parsed["nationality"] = d.parsed_fields["nationality"]
                if d.parsed_fields.get("date_of_birth"):
                    merged_parsed["date_of_birth"] = d.parsed_fields["date_of_birth"]
                if d.parsed_fields.get("gender"):
                    merged_parsed["gender"] = d.parsed_fields["gender"]
            else:
                # Le recto (ou single) apporte les noms
                for key in ("first_name", "last_name"):
                    if d.parsed_fields.get(key):
                        merged_parsed[key] = d.parsed_fields[key]
                # Les champs du recto comblent les trous
                for key in ("date_of_birth", "nationality", "gender", "document_number", "expiration_date"):
                    if key not in merged_parsed and d.parsed_fields.get(key):
                        merged_parsed[key] = d.parsed_fields[key]

    # Portail de sécurité : la carte scannée doit être celle du voyageur
    # réservé. En cas d'écart net, on refuse la vérification (le host voit le
    # drapeau sur le document, le statut ne passe pas à IDENTITY_VERIFIED).
    mismatches: dict[str, bool] = {}
    if docs:
        mismatches = _compute_mismatches(payload, merged_parsed)
        gate_state, gate_field = _evaluate_booked_name_gate(
            booked_first,
            booked_last,
            merged_parsed.get("first_name"),
            merged_parsed.get("last_name"),
            payload.first_name,
            payload.last_name,
        )
        if gate_state == "block":
            if not payload.override_name_gate:
                # Refus strict (409) : la carte n'est manifestement pas celle du
                # réservé. Pour que le guest ne soit PAS définitivement coincé (et
                # le code d'accès jamais dévoilé), il garde une issue : re-cliquer
                # « Continuer quand même » → override_name_gate=true ci-dessous.
                for d in docs:
                    d.mismatch_fields = {"booked_name": True}
                db.commit()
                raise IdentityNameMismatchError(
                    "The name on the scanned document does not match the name "
                    "on the reservation — identity cannot be verified."
                )
            # Offerte en choix explicite par le guest (option « Continuer quand
            # même ») : on procède à la vérification MAIS on flague le document —
            # l'hôte verra le désaccord au dashboard (identity_mismatch). La
            # sécurité passe du hard-block à la transparence, et le voyageur
            # n'est jamais prisonnier d'une réservation hôte mal saisie.
            mismatches["booked_name"] = True
        if gate_state == "flag":
            mismatches["booked_name"] = True
    elif room is None or room.requires_identity_scan:
        # Aucun document scanné alors que l'appartement exige un scan
        # d'identité : refuser. Sans cette garde, le statut passerait à
        # IDENTITY_VERIFIED et le code d'accès serait dévoilé à quelqu'un qui
        # n'a jamais présenté sa carte — le portail serait contourné.
        raise IdentityDocumentRequiredError(
            "This residence requires an identity document — please scan your "
            "ID before confirming."
        )

    if guest:
        guest.first_name = payload.first_name or guest.first_name
        guest.last_name = payload.last_name or guest.last_name
        guest.date_of_birth = payload.date_of_birth or guest.date_of_birth
        guest.nationality = payload.nationality or guest.nationality
        guest.gender = payload.gender or guest.gender

    if docs:
        # Marquer TOUS les documents comme confirmés
        for d in docs:
            d.is_confirmed_by_guest = True
            d.document_number = payload.document_number or d.document_number
            d.expiration_date = payload.expiration_date or d.expiration_date
            d.mismatch_fields = mismatches or None

    checkin.status = CheckInStatus.IDENTITY_VERIFIED

    db.commit()
    db.refresh(checkin)
    return checkin, mismatches


# ---------------------------------------------------------------------------
#  Signature + completion → confirmation email
# ---------------------------------------------------------------------------


def sign_and_complete(db: Session, residence_id: uuid.UUID, checkin_id: uuid.UUID, payload: SignatureInput, background_tasks: BackgroundTasks | None = None) -> CheckIn:
    """Valide la signature du client et marque la réservation comme COMPLETED.

    Enchaîne automatiquement l'envoi de l'email récapitulatif avec toutes
    les informations de l'appartement (code, WiFi, parking, règles, etc.).
    """
    checkin = db.query(CheckIn).filter(CheckIn.id == checkin_id, CheckIn.residence_id == residence_id).first()
    if not checkin:
        raise ValueError("Check-in not found")
    if is_checkin_expired(checkin):
        raise CheckInExpiredError("This check-in link has expired — please request a new link from the residence")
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

    # Notification WebSocket — ne pas bloquer l'envoi de l'email si ça échoue
    try:
        room = db.query(Room).filter(Room.id == checkin.room_id).first()
        guest = db.query(Guest).filter(Guest.id == checkin.guest_id).first()
        guest_name = None
        if guest:
            guest_name = " ".join(filter(None, [guest.first_name, guest.last_name])) or None
        notification_service.notify_reception_checkin_complete(
            residence_id, checkin,
            guest_name=guest_name,
            room_number=room.room_number if room else None,
        )
    except Exception:
        logger.warning("WebSocket notification failed for checkin %s (non-blocking)", checkin.id)

    # Email récapitulatif en tâche de fond — ne bloque PAS la réponse HTTP
    if background_tasks is not None:
        background_tasks.add_task(_send_confirmation_email, db, checkin)
    else:
        # Fallback synchrone (quand BackgroundTasks n'est pas injecté)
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

        residence = db.query(Residence).filter(Residence.id == checkin.residence_id).first()

        email_to = checkin.guest_email or guest.email
        if not email_to:
            logger.warning("No email for guest %s", guest.id)
            return

        guest_name = guest.first_name or "Cher voyageur"
        residence_name = residence.name if residence else "Résidences Salamanca"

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
            reception_phone=residence.reception_phone if residence else None,
            emergency_contact=residence.emergency_contact if residence else None,
            residence_name=residence_name,
            lang=checkin.language,
        )
        logger.info("Confirmation email sent for checkin %s to %s", checkin.id, email_to)
    except Exception as e:
        logger.warning("Failed to send confirmation email for checkin %s: %s", checkin.id, e)
        # Stocker l'échec sur le checkin pour visibilité host dashboard
        checkin.delivery_status = "confirmation_email_failed"
        db.commit()
