import uuid

from sqlalchemy import ForeignKey, String
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base
from app.models.mixins import TimestampMixin, UUIDPKMixin


class Signature(UUIDPKMixin, TimestampMixin, Base):
    __tablename__ = "signatures"

    residence_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("residences.id"), nullable=False, index=True)
    check_in_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("check_ins.id"), nullable=False, index=True)

    image_path: Mapped[str] = mapped_column(String(1024), nullable=False)  # Supabase Storage path, sign via storage_service.get_signed_url()
    accepted_terms: Mapped[bool] = mapped_column(default=False)
    accepted_privacy_policy: Mapped[bool] = mapped_column(default=False)
