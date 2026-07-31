import enum
import uuid

from sqlalchemy import Enum, ForeignKey, Integer, String
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base
from app.models.mixins import TimestampMixin, UUIDPKMixin


class DocumentType(str, enum.Enum):
    PASSPORT = "passport"
    NATIONAL_ID = "national_id"


class IdentityDocument(UUIDPKMixin, TimestampMixin, Base):
    __tablename__ = "identity_documents"

    residence_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("residences.id"), nullable=False, index=True)
    check_in_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("check_ins.id"), nullable=False, index=True)

    document_type: Mapped[DocumentType] = mapped_column(Enum(DocumentType, values_callable=lambda x: [e.value for e in x]), nullable=False)
    image_path: Mapped[str] = mapped_column(String(1024), nullable=False)  # Supabase Storage path, sign via storage_service.get_signed_url()

    side: Mapped[str] = mapped_column(String(10), nullable=False, default="front")
    """Face du document : ``"front"`` (recto), ``"back"`` (verso), ou
    ``"single"`` (passeport / une seule face). Permet le support recto/verso
    pour les cartes nationales (CNIE marocaine — MRZ au verso)."""

    document_number: Mapped[str | None] = mapped_column(String(100))
    expiration_date: Mapped[str | None] = mapped_column(String(20))

    # raw OCR + parsed output, kept for audit / re-parsing if the parser improves
    raw_ocr_text: Mapped[str | None] = mapped_column(String)
    parsed_fields: Mapped[dict | None] = mapped_column(JSONB)

    is_confirmed_by_guest: Mapped[bool] = mapped_column(default=False)

    # Field names (from IdentityConfirmInput) that didn't match what OCR
    # extracted, e.g. {"last_name": true, "nationality": true}. Populated
    # by checkin_service.confirm_identity(). Empty/null means either no
    # mismatch or OCR returned nothing to compare against (never blocks
    # check-in — reception just sees a flag to double check).
    mismatch_fields: Mapped[dict | None] = mapped_column(JSONB)

    # Index de ce voyageur dans la réservation (0 = premier, 1 = second...).
    # Permet de scanner plusieurs pièces d'identité quand number_of_guests > 1.
    # Chaque voyageur adulte doit avoir une pièce (exigence légale Maroc).
    guest_index: Mapped[int] = mapped_column(default=0, nullable=False)
