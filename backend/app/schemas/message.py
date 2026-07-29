import uuid
from datetime import datetime
from typing import Optional, List, Dict, Any

from pydantic import BaseModel, ConfigDict, Field

from app.models.message_thread import ThreadChannel, ThreadStatus
from app.models.message import MessageDirection, MessageStatus, MessageType


class MessageThreadOut(BaseModel):
    """Thread summary for listing conversations."""
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    residence_id: uuid.UUID
    guest_id: uuid.UUID
    channel: ThreadChannel
    external_contact_id: str
    status: ThreadStatus
    last_message_at: Optional[datetime]
    last_message_preview: Optional[str]
    unread_count: int
    created_at: datetime
    updated_at: datetime

    # Guest info (populated by service)
    guest_name: Optional[str] = None
    guest_phone: Optional[str] = None


class MessageOut(BaseModel):
    """Single message in a thread."""
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    thread_id: uuid.UUID
    direction: MessageDirection
    type: MessageType
    status: MessageStatus
    content_text: Optional[str]
    content_media_url: Optional[str]
    content_media_type: Optional[str]
    provider_message_id: Optional[str]
    provider_received_at: Optional[datetime]
    error_code: Optional[str]
    error_message: Optional[str]
    template_name: Optional[str]
    template_language: Optional[str]
    template_parameters: Optional[Dict[str, Any]]
    created_at: datetime
    updated_at: datetime


class MessageThreadDetailOut(MessageThreadOut):
    """Thread with full message history."""
    messages: List[MessageOut] = []


class SendMessageInput(BaseModel):
    """Input for sending a message to a guest."""
    thread_id: uuid.UUID
    content_text: str = Field(..., min_length=1, max_length=4096)


class SendTemplateMessageInput(BaseModel):
    """Input for sending a WhatsApp template message."""
    thread_id: uuid.UUID
    template_name: str
    template_language: str = "en_US"
    parameters: Optional[Dict[str, Any]] = None


class InboundWebhookPayload(BaseModel):
    """Infobip inbound message webhook payload."""
    results: List[Dict[str, Any]]


class DeliveryReportWebhookPayload(BaseModel):
    """Infobip delivery report webhook payload."""
    results: List[Dict[str, Any]]


class ThreadListOut(BaseModel):
    """Paginated list of threads."""
    threads: List[MessageThreadOut]
    total: int
    page: int
    page_size: int


class WebhookVerificationResponse(BaseModel):
    """Response for webhook verification (if needed by provider)."""
    challenge: Optional[str] = None