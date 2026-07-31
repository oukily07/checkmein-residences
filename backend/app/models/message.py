"""Message and message thread models for unified messaging."""

import enum
import uuid
from datetime import datetime
from typing import Optional

from sqlalchemy import DateTime, Enum, ForeignKey, Index, Integer, String, Text, UniqueConstraint
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base
from app.models.mixins import TimestampMixin, UUIDPKMixin


class ThreadChannel(str, enum.Enum):
    """Communication channel for a conversation thread."""

    WHATSAPP = "whatsapp"
    SMS = "sms"
    EMAIL = "email"


class ThreadStatus(str, enum.Enum):
    """Status of a conversation thread."""

    OPEN = "open"
    CLOSED = "closed"
    BLOCKED = "blocked"


class MessageDirection(str, enum.Enum):
    """Direction of a message relative to the residence."""

    INBOUND = "inbound"  # Guest -> Residence
    OUTBOUND = "outbound"  # Residence -> Guest


class MessageStatus(str, enum.Enum):
    """Delivery status of a message."""

    PENDING = "pending"  # Queued for sending
    SENT = "sent"  # Accepted by provider
    DELIVERED = "delivered"  # Delivered to recipient device
    READ = "read"  # Read by recipient (WhatsApp blue ticks)
    FAILED = "failed"  # Failed to send/deliver


class MessageType(str, enum.Enum):
    """Type of message content."""

    TEXT = "text"
    IMAGE = "image"
    VIDEO = "video"
    DOCUMENT = "document"
    AUDIO = "audio"
    LOCATION = "location"
    CONTACT = "contact"
    TEMPLATE = "template"
    INTERACTIVE = "interactive"  # Buttons, lists, etc.


class MessageThread(UUIDPKMixin, TimestampMixin, Base):
    """A conversation thread between a residence and a guest.

    Each thread is scoped to a single residence and guest, grouped by channel.
    Multiple threads can exist for the same guest across different channels.
    """

    __tablename__ = "message_threads"

    residence_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("residences.id"), nullable=False, index=True
    )

    guest_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("guests.id"), nullable=False, index=True
    )

    channel: Mapped[ThreadChannel] = mapped_column(Enum(ThreadChannel), nullable=False)

    # Provider-specific contact identifier (e.g., WhatsApp phone number in E.164)
    external_contact_id: Mapped[str] = mapped_column(String(50), nullable=False, index=True)

    status: Mapped[ThreadStatus] = mapped_column(Enum(ThreadStatus), default=ThreadStatus.OPEN, nullable=False)

    # Last message preview for list views
    last_message_preview: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    last_message_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)

    # Unread count for the residence staff (incremented on inbound, cleared on read)
    unread_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)

    # Relationships
    messages: Mapped[list["Message"]] = relationship(
        "Message", back_populates="thread", cascade="all, delete-orphan", lazy="dynamic"
    )

    # Ensure one thread per residence+guest+channel+contact
    __table_args__ = (
        UniqueConstraint("residence_id", "guest_id", "channel", "external_contact_id", name="uq_thread_residence_guest_channel"),
        Index("ix_thread_residence_status_updated", "residence_id", "status", "updated_at"),
    )


class Message(UUIDPKMixin, TimestampMixin, Base):
    """A single message within a conversation thread."""

    __tablename__ = "messages"

    thread_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("message_threads.id", ondelete="CASCADE"), nullable=False, index=True
    )

    direction: Mapped[MessageDirection] = mapped_column(Enum(MessageDirection), nullable=False)
    type: Mapped[MessageType] = mapped_column(Enum(MessageType), nullable=False)
    status: Mapped[MessageStatus] = mapped_column(Enum(MessageStatus), default=MessageStatus.PENDING, nullable=False)

    # Content
    content_text: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    content_media_url: Mapped[Optional[str]] = mapped_column(String(2048), nullable=True)
    content_media_type: Mapped[Optional[str]] = mapped_column(String(100), nullable=True)
    content_media_size: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)

    # Template-specific fields
    template_name: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    template_language: Mapped[Optional[str]] = mapped_column(String(10), nullable=True)
    template_parameters: Mapped[Optional[dict]] = mapped_column(JSONB, nullable=True)

    # Provider tracking (Infobip message ID, etc.)
    provider_message_id: Mapped[Optional[str]] = mapped_column(String(255), nullable=True, unique=True, index=True)
    provider_received_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)

    # Error tracking
    error_code: Mapped[Optional[str]] = mapped_column(String(100), nullable=True)
    error_message: Mapped[Optional[str]] = mapped_column(Text, nullable=True)

    # Relationship
    thread: Mapped["MessageThread"] = relationship("MessageThread", back_populates="messages")

    __table_args__ = (
        Index("ix_message_thread_created", "thread_id", "created_at"),
        Index("ix_message_provider_id", "provider_message_id"),
    )