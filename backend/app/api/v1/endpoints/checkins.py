import asyncio
import hmac
import logging
import uuid

from fastapi import APIRouter, BackgroundTasks, Depends, File, Form, HTTPException, Query, Request, UploadFile, WebSocket, WebSocketDisconnect, status
from sqlalchemy.orm import Session

from app.api.deps import get_current_residence_id
from app.core.config import settings
from app.core.rate_limit import limiter
from app.core.security import JWTError, decode_supabase_token
from app.db.session import get_db
from app.models.checkin import CheckIn
from app.models.guest import Guest
from app.models.identity_document import DocumentType, IdentityDocument
from app.models.residence import Residence
from app.models.room import Room
from app.models.staff_profile import StaffProfile
from app.schemas.checkin import CheckInOut, IdentityConfirmInput, IdentityConfirmOut, ReceptionCheckInOut, SignatureInput, VerifyFieldInput, VerifyFieldOut
from app.schemas.guest import GuestOut
from app.services import booking_service, guest_flow_service, notification_service, ocr_service, storage_service

# Max identity document upload size: 10 MB (generous for phone camera photos)
_MAX_IDENTITY_FILE_SIZE = 10 * 1024 * 1024

router = APIRouter()

logger = logging.getLogger(__name__)


def _get_checkin_or_404(db: Session, checkin_id: uuid.UUID) -> CheckIn:
    checkin = db.query(CheckIn).filter(CheckIn.id == checkin_id).first()
    if not checkin:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Check-in not found")
    if guest_flow_service.is_checkin_expired(checkin):
        raise HTTPException(
            status_code=status.HTTP_410_GONE,
            detail="This check-in link has expired — please request a new link from the residence",
        )
    return checkin


def _require_link_token(checkin: CheckIn, token: str | None) -> None:
    """Portail de sécurité des endpoints publics de mutation du parcours guest.

    Le ``checkin_id`` (UUID) transite dans l'URL du parcours client
    (``/r/{link_token}/checkin/identity?checkin_id=...``) et est aussi présent
    dans les réponses — il n'est PAS secret. Sans cette garde, un attaquant qui
    obtient un UUID (devine, fuite de log, scraping du dashboard…) peut uploader
    une pièce d'identité, confirmer ou signer à la place du vrai voyageur.

    Le ``link_token`` (24 caractères URL-safe, généré par
    ``booking_service._generate_link_token``) EST le secret du lien : il n'est
    transmis que dans l'email/le QR reçu par le voyageur. Toute mutation exige
    donc qu'il corresponde au token de la réservation. Comparaison à temps
    constant (``hmac.compare_digest``) — pas d'énumération par timing.

    404 (pas 403/401) : ne pas révéler qu'un ``checkin_id`` existe.
    """
    if not checkin.link_token or not token:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Check-in not found")
    if not hmac.compare_digest(token, checkin.link_token):
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Check-in not found")


def _require_residence_active(db: Session, residence_id: uuid.UUID) -> None:
    """Coupe les MUTATIONS du parcours guest d'une résidence SUSPENDUE.

    Le toggle de service (``super_admin.py``) désactive une résidence pour
    non-paiement. Le staff est déjà bloqué côté dashboard (``deps.py``) ; ici
    on bloque aussi upload identité / confirm / signature pour qu'une
    résidence suspendue cesse d'accueillir de nouveaux arrivants. La
    consultation (``resolve_booking_link``) reste active : le guest voit un
    message de service indisponible au lieu d'une 404.
    """
    residence = db.query(Residence).filter(Residence.id == residence_id).first()
    if residence and not residence.is_active:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Service temporairement indisponible pour cette résidence",
        )


# ---- Guest-facing (public, resolved via link_token — no auth) ----

@router.post("/public/{checkin_id}/identity", response_model=dict)
@limiter.limit(settings.RATE_LIMIT_CHECKIN_IDENTITY)
async def public_upload_identity(
    request: Request,
    checkin_id: uuid.UUID,
    token: str = Query(..., description="link_token de la réservation — le code du lien /r/{code}"),
    document_type: DocumentType = Form(...),
    file: UploadFile = File(...),
    side: str = Form("front"),
    capture_laplacian_variance: str | None = Form(None),
    capture_sharpness: str | None = Form(None),
    capture_brightness: str | None = Form(None),
    db: Session = Depends(get_db),
):
    checkin = _get_checkin_or_404(db, checkin_id)
    _require_link_token(checkin, token)
    _require_residence_active(db, checkin.residence_id)

    # Validate side parameter
    if side not in ("front", "back", "single"):
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="side must be 'front', 'back', or 'single'")

    # Validate uploaded file is an image and within size limits before any processing
    if not file.content_type or not file.content_type.startswith("image/"):
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="File must be an image (JPEG/PNG)")

    image_bytes = await file.read()
    if len(image_bytes) > _MAX_IDENTITY_FILE_SIZE:
        raise HTTPException(status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE, detail="File too large — max 10 MB")

    # Magic bytes + dimensions (anti-SVG/anti-decompression-bomb) — le
    # content-type déclaré par le client ne fait pas foi ; on lit l'en-tête
    # réelle AVANT tout décodage pixel (cv2/doctr).
    from app.services.ocr_utils import validate_image_bytes

    try:
        validate_image_bytes(image_bytes)
    except ValueError as e:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(e))

    # OCR = inference torch synchrone (CPU-bound). Dans un endpoint ``async``
    # un appel direct bloquerait TOUT l'event loop (les autres guests, les
    # WebSockets du dashboard, les healthchecks) pendant les 3-6 s du scan.
    # ``asyncio.to_thread`` le déporte dans un thread : l'event loop reste
    # libre, la concurrence est gérée par uvicorn (pas de multi-workers, qui
    # rechargerait le modèle torch dans chaque process — 2x RAM et 2x charge).
    ocr_result = await asyncio.to_thread(
        ocr_service.extract_identity_fields, image_bytes, document_type=document_type.value
    )

    # Capture-quality data for blur-threshold calibration — logged server-side
    # and stored in parsed_fields._capture_quality for later analysis.
    capture_quality = {}
    if capture_laplacian_variance is not None:
        try:
            capture_quality["laplacian_variance"] = int(capture_laplacian_variance)
            capture_quality["sharpness"] = capture_sharpness or "ok"
            capture_quality["brightness"] = capture_brightness or "ok"
        except (ValueError, TypeError):
            pass  # ignore malformed quality data

    try:
        guest_flow_service.attach_identity_document(
            db, checkin.residence_id, checkin_id, document_type, image_bytes, ocr_result,
            capture_quality=capture_quality or None,
            side=side,
        )
    except guest_flow_service.CheckInExpiredError as e:
        raise HTTPException(status_code=status.HTTP_410_GONE, detail=str(e))
    except ValueError as e:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(e))
    except Exception as e:  # noqa: BLE001 — échec stockage/DB après un OCR réussi
        # L'OCR a déjà tourné : ce qui reste peut échouer, c'est l'enregistrement
        # de l'image (Supabase indisponible) ou la transaction. Sans ce catch ce
        # serait un 500 sans détail → le guest verrait « analyse » puis un
        # échec muet. 502 = problème d'infrastructure, pas du payload client.
        logger.warning("Identity document storage failed for checkin=%s: %s", checkin_id, e)
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="La photo n'a pas pu être enregistrée — veuillez réessayer",
        ) from e

    # returned so the frontend can pre-fill the confirmation screen (Step 4)
    return ocr_result


@router.post("/public/{checkin_id}/identity/confirm", response_model=IdentityConfirmOut)
@limiter.limit(settings.RATE_LIMIT_CHECKIN_IDENTITY)
def public_confirm_identity(request: Request, checkin_id: uuid.UUID, payload: IdentityConfirmInput, token: str = Query(..., description="link_token de la réservation"), db: Session = Depends(get_db)):
    checkin = _get_checkin_or_404(db, checkin_id)
    _require_link_token(checkin, token)
    _require_residence_active(db, checkin.residence_id)
    try:
        checkin, mismatches = guest_flow_service.confirm_identity(db, checkin.residence_id, checkin_id, payload)
    except guest_flow_service.CheckInExpiredError as e:
        raise HTTPException(status_code=status.HTTP_410_GONE, detail=str(e))
    except guest_flow_service.IdentityDocumentRequiredError as e:
        # L'appartement exige un scan d'identité et aucune pièce n'a été
        # scannée : on refuse — pas de vérification sans document.
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(e))
    except guest_flow_service.IdentityNameMismatchError as e:
        # La carte scannée ne correspond pas au nom réservé par l'hôte :
        # refus de la vérification, statut inchangé.
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(e))
    except ValueError as e:
        # Statut déjà vérifié/complété (double-clic « Confirmer », retry du
        # frontend) — le service lève ValueError sur la garde de statut.
        # Sans ce catch, ce serait un 500 ; on renvoie un 400 propre.
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(e))
    return IdentityConfirmOut(
        **CheckInOut.model_validate(checkin).model_dump(),
        has_mismatch=bool(mismatches),
        mismatch_fields=mismatches,
    )


@router.post("/public/{checkin_id}/identity/verify-field", response_model=VerifyFieldOut)
@limiter.limit(settings.RATE_LIMIT_CHECKIN_IDENTITY)
def public_verify_field(
    request: Request,
    checkin_id: uuid.UUID,
    payload: VerifyFieldInput,
    db: Session = Depends(get_db),
):
    """Compare one identity field the guest typed against what OCR extracted
    from their document photo.

    The frontend already holds the OCR result from the upload step — it
    passes ``ocr_value`` along with ``user_input`` so the server can compute
    a normalised Levenshtein distance.  When the distance is small enough,
    a ``suggestion`` is returned so the guest can correct a typo with one
    tap.

    This is particularly useful in the **low-confidence** flow (no MRZ,
    heuristic extraction) where fields are not auto-filled and the guest
    types them by hand — OCR runs as a silent supervisor and catches
    mismatches.

    .. note::
       The ``checkin_id`` in the URL is not actually used for DB lookups
       (the endpoint is stateless).  It's there so the frontend can call
       the same ``/public/{id}/identity/*`` pattern consistently.
    """
    from app.services.ocr_utils import verify_field

    result = verify_field(
        user_input=payload.user_input or "",
        ocr_value=payload.ocr_value,
    )
    return VerifyFieldOut(field=payload.field, **result)


@router.post("/public/{checkin_id}/sign", response_model=CheckInOut)
@limiter.limit(settings.RATE_LIMIT_CHECKIN_START)
async def public_sign(request: Request, checkin_id: uuid.UUID, payload: SignatureInput, background_tasks: BackgroundTasks, token: str = Query(..., description="link_token de la réservation"), db: Session = Depends(get_db)):
    checkin = _get_checkin_or_404(db, checkin_id)
    _require_link_token(checkin, token)
    _require_residence_active(db, checkin.residence_id)
    try:
        return guest_flow_service.sign_and_complete(db, checkin.residence_id, checkin_id, payload, background_tasks=background_tasks)
    except guest_flow_service.CheckInExpiredError as e:
        raise HTTPException(status_code=status.HTTP_410_GONE, detail=str(e))
    except ValueError as e:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(e))


# ---- Reception dashboard (authenticated, tenant-scoped) ----

@router.get("", response_model=list[ReceptionCheckInOut])
def list_checkins(residence_id: uuid.UUID = Depends(get_current_residence_id), db: Session = Depends(get_db)):
    checkins = db.query(CheckIn).filter(CheckIn.residence_id == residence_id).order_by(CheckIn.created_at.desc()).all()
    out = []
    for c in checkins:
        room = db.query(Room).filter(Room.id == c.room_id).first()
        guest = db.query(Guest).filter(Guest.id == c.guest_id).first()
        doc = (
            db.query(IdentityDocument)
            .filter(IdentityDocument.check_in_id == c.id, IdentityDocument.is_confirmed_by_guest.is_(True))
            .first()
        )
        out.append(
            ReceptionCheckInOut(
                id=c.id,
                room_number=room.room_number if room else "?",
                status=c.status,
                guest=GuestOut.model_validate(guest) if guest else None,
                identity_verified=doc is not None,
                identity_mismatch=bool(doc.mismatch_fields) if doc else False,
                signed=c.status.value in ("signed", "completed"),
                arrival_time=c.arrival_time,
            )
        )
    return out


@router.get("/{checkin_id}/identity/document-url")
def get_identity_document_url(
    checkin_id: uuid.UUID,
    residence_id: uuid.UUID = Depends(get_current_residence_id),
    db: Session = Depends(get_db),
):
    """Return short-lived signed URLs for viewing the guest's uploaded
    identity document images (front + back si recto/verso)."""
    docs = (
        db.query(IdentityDocument)
        .filter(
            IdentityDocument.check_in_id == checkin_id,
            IdentityDocument.residence_id == residence_id,
        )
        .all()
    )
    if not docs:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="No identity document for this check-in")
    urls = {}
    for d in docs:
        signed = storage_service.get_signed_url(settings.SUPABASE_BUCKET_IDENTITY, d.image_path)
        urls[d.side] = {"url": signed, "expires_in_seconds": storage_service.SIGNED_URL_EXPIRY_SECONDS}
    return urls


@router.websocket("/ws/{residence_id}")
async def reception_ws(websocket: WebSocket, residence_id: uuid.UUID, token: str | None = None, db: Session = Depends(get_db)):
    """Reception dashboard connects here for live check-in notifications.

    Browsers can't set an Authorization header on a WebSocket handshake, so
    the frontend passes the Supabase access token as a `?token=` query
    param instead (e.g. `wss://.../ws/{residence_id}?token=<access_token>`).
    We verify it exactly like an HTTP request — decode it, look up the
    staff_profiles row, and confirm the caller actually belongs to
    `residence_id` — before accepting the connection, so a guest or an admin
    from a different residence can't listen in on another residence's check-ins.
    """
    if not token:
        await websocket.close(code=4401, reason="Missing token")
        return

    try:
        payload = decode_supabase_token(token)
    except JWTError:
        await websocket.close(code=4401, reason="Invalid or expired token")
        return

    user_id = payload.get("sub")
    if not user_id:
        await websocket.close(code=4401, reason="Malformed token")
        return

    # ``sub`` peut être un string non-UUID forgé → un uuid.UUID() lèverait
    # ValueError et crasherait le handshake en 500 ; on clôt proprement.
    try:
        user_uuid = uuid.UUID(user_id)
    except (ValueError, TypeError):
        await websocket.close(code=4401, reason="Malformed token")
        return

    profile = db.query(StaffProfile).filter(StaffProfile.id == user_uuid, StaffProfile.is_active.is_(True)).first()
    if not profile or profile.residence_id != residence_id:
        await websocket.close(code=4403, reason="Not authorized for this residence")
        return

    await notification_service.register_connection(residence_id, websocket)
    try:
        while True:
            await websocket.receive_text()  # keep-alive / ignore inbound
    except WebSocketDisconnect:
        notification_service.unregister_connection(residence_id, websocket)
