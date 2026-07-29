import uuid
from datetime import datetime

from sqlalchemy import DateTime, ForeignKey, func
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column


class UUIDPKMixin:
    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )


class TimestampMixin:
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )


class TenantMixin:
    """Every guest-facing / operational table is scoped to a residence. Never
    trust a client-supplied residence_id for filtering — it must come from the
    authenticated principal (see app/api/deps.py)."""

    @classmethod
    def residence_fk(cls):
        return mapped_column(UUID(as_uuid=True), ForeignKey("residences.id"), nullable=False, index=True)
