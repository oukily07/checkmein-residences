import hmac
import logging
import uuid
from typing import Optional

logger = logging.getLogger(__name__)

from fastapi import APIRouter, Depends, Header, HTTPException, Request, status
from pydantic import BaseModel, ConfigDict
from sqlalchemy.orm import Session

from app.api.deps import get_current_residence_id
from app.core.config import settings
from app.core.rate_limit import limiter
from app.db.session import get_db
from app.models.guest import Guest
from app.models.message import MessageDirection, MessageStatus, MessageType
from app.models.message_thread import ThreadStatus
from app.schemas.message import (
    MessageOut,
    MessageThreadDetailOut,
    MessageThreadOut,
    SendMessageInput,
    SendTemplateMessageInput,
    ThreadListOut,
)
from app.services import messaging_service

router = APIRouter()


def _verify_infobip_webhook(x_webhook_secret: str | None) -> None:
    """Infobip doesn't offer HMAC body-signing on these webhook types —
    their own docs recommend securing the endpoint with an authorization
    header instead. We configure a shared secret as a custom header on the
    Infobip webhook subscription and check it here with a constant-time
    comparison, so a forged POST from the open internet is rejected before
    it can create fake inbound messages or delivery reports.

    Trois cas :
      - Secret configuré      → comparé à temps constant ; écart → 401.
      - Infobip activé mais secret absent (``INFOBIP_BASE_URL`` défini, pas de
        secret) → on REFUSE (503) : un webhook public sans secret peut être
        forgé (création de messages entrants/delivery reports factices). C'est
        une erreur de config serveur, d'où le 503 plutôt que 401.
      - Rien de configuré (dev local) → on laisse passer pour ne pas bloquer.
    """
    if settings.INFOBIP_WEBHOOK_SECRET:
        if not x_webhook_secret or not hmac.compare_digest(x_webhook_secret, settings.INFOBIP_WEBHOOK_SECRET):
            raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid webhook secret")
        return
    if settings.INFOBIP_BASE_URL:
        # Infobip activé en production mais secret manquant → fail-closed.
        logger.error("INFOBIP_WEBHOOK_SECRET is not set but Infobip is configured — refusing webhook (fail-closed)")
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Webhook not configured — set INFOBIP_WEBHOOK_SECRET",
        )


# Protection contre les abus sur les webhooks publics : le secret (s'il est
# configuré) filtre déjà la grande majorité, mais un rate limit IP évite le
# bourrage/le flood résiduel quand le secret est absent en dev.
_WEBHOOK_RATE_LIMIT = "60/minute"


# ---- Request/Response models ----

class MarkThreadReadResponse(BaseModel):
    success: bool


class SendMessageResponse(MessageOut):
    pass


# ---- Endpoints ----

@router.get("/threads", response_model=ThreadListOut)
def list_threads(
    residence_id: uuid.UUID = Depends(get_current_residence_id),
    status: Optional[ThreadStatus] = None,
    page: int = 1,
    page_size: int = 20,
    db: Session = Depends(get_db),
):
    """List all message threads for the current residence."""
    threads, total = messaging_service.get_threads_for_residence(
        db, residence_id, status=status, page=page, page_size=page_size
    )

    # Convert to output schema with guest info
    thread_outs = []
    for thread in threads:
        guest = db.query(Guest).filter(Guest.id == thread.guest_id).first()
        thread_outs.append(
            MessageThreadOut(
                id=thread.id,
                residence_id=thread.residence_id,
                guest_id=thread.guest_id,
                channel=thread.channel,
                external_contact_id=thread.external_contact_id,
                status=thread.status,
                last_message_at=thread.last_message_at,
                last_message_preview=thread.last_message_preview,
                unread_count=thread.unread_count,
                created_at=thread.created_at,
                updated_at=thread.updated_at,
                guest_name=f"{guest.first_name or ''} {guest.last_name or ''}".strip() or None if guest else None,
                guest_phone=guest.phone if guest else None,
            )
        )

    return ThreadListOut(threads=thread_outs, total=total, page=page, page_size=page_size)


@router.get("/threads/{thread_id}", response_model=MessageThreadDetailOut)
def get_thread(
    thread_id: uuid.UUID,
    residence_id: uuid.UUID = Depends(get_current_residence_id),
    limit: int = 100,
    db: Session = Depends(get_db),
):
    """Get a thread with its full message history."""
    thread = messaging_service.get_thread_with_messages(db, thread_id, residence_id, limit=limit)
    if not thread:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Thread not found")

    # Build output with guest info
    guest = db.query(Guest).filter(Guest.id == thread.guest_id).first()
    messages_out = [
        MessageOut(
            id=m.id,
            thread_id=m.thread_id,
            direction=m.direction,
            type=m.type,
            status=m.status,
            content_text=m.content_text,
            content_media_url=m.content_media_url,
            content_media_type=m.content_media_type,
            provider_message_id=m.provider_message_id,
            provider_received_at=m.provider_received_at,
            error_code=m.error_code,
            error_message=m.error_message,
            template_name=m.template_name,
            template_language=m.template_language,
            template_parameters=m.template_parameters,
            created_at=m.created_at,
            updated_at=m.updated_at,
        )
        for m in thread.messages
    ]

    return MessageThreadDetailOut(
        id=thread.id,
        residence_id=thread.residence_id,
        guest_id=thread.guest_id,
        channel=thread.channel,
        external_contact_id=thread.external_contact_id,
        status=thread.status,
        last_message_at=thread.last_message_at,
        last_message_preview=thread.last_message_preview,
        unread_count=thread.unread_count,
        created_at=thread.created_at,
        updated_at=thread.updated_at,
        guest_name=f"{guest.first_name or ''} {guest.last_name or ''}".strip() or None if guest else None,
        guest_phone=guest.phone if guest else None,
        messages=messages_out,
    )


@router.post("/threads/{thread_id}/messages", response_model=SendMessageResponse)
def send_message(
    thread_id: uuid.UUID,
    payload: SendMessageInput,
    residence_id: uuid.UUID = Depends(get_current_residence_id),
    db: Session = Depends(get_db),
):
    """Send a text message to a guest."""
    try:
        message = messaging_service.send_message_to_guest(
            db, residence_id, thread_id, payload.content_text
        )
    except messaging_service.ThreadNotFoundError:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Thread not found")
    except messaging_service.GuestNotFoundError:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail="Guest has no phone number"
        )
    except messaging_service.MessagingError as e:
        raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail=str(e))

    return SendMessageResponse(
        id=message.id,
        thread_id=message.thread_id,
        direction=message.direction,
        type=message.type,
        status=message.status,
        content_text=message.content_text,
        content_media_url=message.content_media_url,
        content_media_type=message.content_media_type,
        provider_message_id=message.provider_message_id,
        provider_received_at=message.provider_received_at,
        error_code=message.error_code,
        error_message=message.error_message,
        template_name=message.template_name,
        template_language=message.template_language,
        template_parameters=message.template_parameters,
        created_at=message.created_at,
        updated_at=message.updated_at,
    )


@router.post("/threads/{thread_id}/template", response_model=SendMessageResponse)
def send_template_message(
    thread_id: uuid.UUID,
    payload: SendTemplateMessageInput,
    residence_id: uuid.UUID = Depends(get_current_residence_id),
    db: Session = Depends(get_db),
):
    """Send a WhatsApp template message to a guest."""
    try:
        message = messaging_service.send_template_to_guest(
            db,
            residence_id,
            thread_id,
            payload.template_name,
            payload.template_language,
            payload.parameters,
        )
    except messaging_service.ThreadNotFoundError:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Thread not found")
    except messaging_service.GuestNotFoundError:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail="Guest has no phone number"
        )
    except messaging_service.MessagingError as e:
        raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail=str(e))

    return SendMessageResponse(
        id=message.id,
        thread_id=message.thread_id,
        direction=message.direction,
        type=message.type,
        status=message.status,
        content_text=message.content_text,
        content_media_url=message.content_media_url,
        content_media_type=message.content_media_type,
        provider_message_id=message.provider_message_id,
        provider_received_at=message.provider_received_at,
        error_code=message.error_code,
        error_message=message.error_message,
        template_name=message.template_name,
        template_language=message.template_language,
        template_parameters=message.template_parameters,
        created_at=message.created_at,
        updated_at=message.updated_at,
    )


@router.post("/threads/{thread_id}/read", response_model=MarkThreadReadResponse)
def mark_thread_read(
    thread_id: uuid.UUID,
    residence_id: uuid.UUID = Depends(get_current_residence_id),
    db: Session = Depends(get_db),
):
    """Mark all messages in a thread as read (clear unread count)."""
    success = messaging_service.mark_thread_read(db, thread_id, residence_id)
    if not success:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Thread not found")
    return MarkThreadReadResponse(success=True)


# ---- Webhooks (public, no auth) ----

@router.post("/webhooks/infobip/inbound")
@limiter.limit(_WEBHOOK_RATE_LIMIT)
async def infobip_inbound_webhook(
    request: Request,
    db: Session = Depends(get_db),
    x_webhook_secret: str | None = Header(default=None),
):
    """Receive inbound WhatsApp messages from Infobip.

    Infobip will POST to this endpoint when a guest sends a message.
    """
    _verify_infobip_webhook(x_webhook_secret)
    payload = await request.json()
    try:
        messages = messaging_service.process_inbound_webhook(db, payload)
        return {"received": len(messages)}
    except Exception as e:
        # IMPORTANT : on RE-LÈVE (→ HTTP 500) pour que Infobip RENVOIE le
        # webhook. Retourner 200 ici (« received: 0 ») serait pris par Infobip
        # comme un succès → le message WhatsApp entrant du client serait
        # définitivement perdu sans jamais apparaître dans le dashboard hôte.
        logger.error("Inbound webhook processing failed (returning 500 for Infobip retry): %s", e, exc_info=True)
        raise


@router.post("/webhooks/infobip/delivery")
@limiter.limit(_WEBHOOK_RATE_LIMIT)
async def infobip_delivery_webhook(
    request: Request,
    db: Session = Depends(get_db),
    x_webhook_secret: str | None = Header(default=None),
):
    """Receive delivery reports from Infobip.

    Infobip will POST to this endpoint when message status changes
    (sent -> delivered -> read).
    """
    _verify_infobip_webhook(x_webhook_secret)
    payload = await request.json()
    try:
        updated = messaging_service.process_delivery_report(db, payload)
        return {"updated": updated}
    except Exception as e:
        # Idem inbound : 200 = succès pour Infobip → report de livraison perdu
        # (statut affiché au hôte resté « pending »). 500 → Infobip renvoie.
        logger.error("Delivery webhook processing failed (returning 500 for Infobip retry): %s", e, exc_info=True)
        raise
