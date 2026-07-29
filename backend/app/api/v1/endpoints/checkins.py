import uuid

from fastapi import APIRouter, Depends, File, Form, HTTPException, Request, UploadFile, WebSocket, WebSocketDisconnect, status
from sqlalchemy.orm import Session

from app.api.deps import get_current_residence_id
from app.core.config import settings
from app.core.rate_limit import limiter
from app.core.security import JWTError, decode_supabase_token
from app.db.session import get_db
from app.models.checkin import CheckIn
from app.models.guest import Guest
from app.models.residence import Residence
from app.models.identity_document import DocumentType, IdentityDocument
from app.models.room import Room
from app.models.staff_profile import StaffProfile
from app.schemas.checkin import CheckInOut, IdentityConfirmInput, IdentityConfirmOut, ReceptionCheckInOut, SignatureInput, VerifyFieldInput, VerifyFieldOut
from app.schemas.guest import GuestOut, GuestRegistrationInput
from app.services import checkin_service, guest_flow_service, notification_service, ocr_service, room_service, storage_service

# Max identity document upload size: 10 MB (generous for phone camera photos)
_MAX_IDENTITY_FILE_SIZE = 10 * 1024 * 1024

router = APIRouter()


def _get_checkin_or_404(db: Session, checkin_id: uuid.UUID) -> CheckIn:
    checkin = db.query(CheckIn).filter(CheckIn.id == checkin_id).first()
    if not checkin:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Check-in not found")
    if checkin_service.is_checkin_expired(checkin):
        raise HTTPException(
            status_code=status.HTTP_410_GONE,
            detail="This check-in link has expired — please rescan the room QR code",
        )
    return checkin


# ---- Guest-facing (public, resolved via QR code — no auth) ----

@router.post("/public/{code}/start", response_model=CheckInOut)
@limiter.limit(settings.RATE_LIMIT_CHECKIN_START)
def public_start_checkin(request: Request, code: str, payload: GuestRegistrationInput, db: Session = Depends(get_db)):
    qr = room_service.resolve_qr_code(db, code)
    if not qr:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Invalid QR code")

    # Block check-in start if the residence's service has been disabled
    # by a super admin (e.g. non-payment, temporary suspension).
    hotel = db.query(Hotel).filter(Residence.id == qr.residence_id).first()
    if not hotel or not hotel.is_active:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="This hotel's service is currently unavailable — please contact the reception desk",
        )

    try:
        return checkin_service.start_checkin(db, qr.residence_id, qr.room_id, payload)
    except checkin_service.DuplicateCheckInError as e:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(e))


@router.post("/public/{checkin_id}/identity", response_model=dict)
@limiter.limit(settings.RATE_LIMIT_CHECKIN_IDENTITY)
async def public_upload_identity(
    request: Request,
    checkin_id: uuid.UUID,
    document_type: DocumentType = Form(...),
    file: UploadFile = File(...),
    capture_laplacian_variance: str | None = Form(None),
    capture_sharpness: str | None = Form(None),
    capture_brightness: str | None = Form(None),
    db: Session = Depends(get_db),
):
    checkin = _get_checkin_or_404(db, checkin_id)

    # Validate uploaded file is an image and within size limits before any processing
    if not file.content_type or not file.content_type.startswith("image/"):
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="File must be an image (JPEG/PNG)")

    image_bytes = await file.read()
    if len(image_bytes) > _MAX_IDENTITY_FILE_SIZE:
        raise HTTPException(status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE, detail="File too large — max 10 MB")

    ocr_result = ocr_service.extract_identity_fields(image_bytes, document_type=document_type.value)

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
        )
    except guest_flow_service.CheckInExpiredError as e:
        raise HTTPException(status_code=status.HTTP_410_GONE, detail=str(e))

    # returned so the frontend can pre-fill the confirmation screen (Step 4)
    return ocr_result


@router.post("/public/{checkin_id}/identity/confirm", response_model=IdentityConfirmOut)
@limiter.limit(settings.RATE_LIMIT_CHECKIN_IDENTITY)
def public_confirm_identity(request: Request, checkin_id: uuid.UUID, payload: IdentityConfirmInput, db: Session = Depends(get_db)):
    checkin = _get_checkin_or_404(db, checkin_id)
    try:
        checkin, mismatches = guest_flow_service.confirm_identity(db, checkin.residence_id, checkin_id, payload)
    except guest_flow_service.CheckInExpiredError as e:
        raise HTTPException(status_code=status.HTTP_410_GONE, detail=str(e))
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
async def public_sign(request: Request, checkin_id: uuid.UUID, payload: SignatureInput, db: Session = Depends(get_db)):
    checkin = _get_checkin_or_404(db, checkin_id)
    try:
        return guest_flow_service.sign_and_complete(db, checkin.residence_id, checkin_id, payload)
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
                guest=GuestOut.model_validate(guest),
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
    """Return a short-lived signed URL for viewing the guest's uploaded
    identity document image.  The residence must own the check-in."""
    doc = (
        db.query(IdentityDocument)
        .filter(
            IdentityDocument.check_in_id == checkin_id,
            IdentityDocument.residence_id == residence_id,
        )
        .first()
    )
    if not doc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="No identity document for this check-in")
    signed = storage_service.get_signed_url(settings.SUPABASE_BUCKET_IDENTITY, doc.image_path)
    return {"url": signed, "expires_in_seconds": storage_service.SIGNED_URL_EXPIRY_SECONDS}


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

    profile = db.query(StaffProfile).filter(StaffProfile.id == uuid.UUID(user_id), StaffProfile.is_active.is_(True)).first()
    if not profile or profile.residence_id != residence_id:
        await websocket.close(code=4403, reason="Not authorized for this residence")
        return

    await notification_service.register_connection(residence_id, websocket)
    try:
        while True:
            await websocket.receive_text()  # keep-alive / ignore inbound
    except WebSocketDisconnect:
        notification_service.unregister_connection(residence_id, websocket)
