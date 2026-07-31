import enum
import uuid

from sqlalchemy import Enum, ForeignKey, String
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base
from app.models.mixins import TimestampMixin


class StaffRole(str, enum.Enum):
    SUPER_ADMIN = "super_admin"
    ADMIN = "admin"
    STAFF = "staff"


class StaffProfile(TimestampMixin, Base):
    """Mirrors a row in Supabase's auth.users table. We don't own
    authentication (Supabase does — password hashing, email verification,
    sessions) — this table only holds the app-specific bits: which residence a
    staff member belongs to and their role.

    `id` is NOT auto-generated here: it's set to match auth.users.id at
    creation time (see backend/supabase/schema.sql for the trigger that
    keeps this in sync automatically on signup/invite)."""

    __tablename__ = "users"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True)

    # nullable: super admins aren't tied to a residence
    residence_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("residences.id"), nullable=True, index=True
    )

    email: Mapped[str] = mapped_column(String(255), nullable=False)
    # Managed by Supabase Auth — stored here only because the table has
    # a NOT NULL constraint. Never verified locally.
    hashed_password: Mapped[str] = mapped_column(String(255), nullable=False)
    full_name: Mapped[str] = mapped_column(String(255), nullable=False)
    role: Mapped[StaffRole] = mapped_column(
        Enum(StaffRole, values_callable=lambda x: [e.value for e in x]),
        nullable=False,
    )
    is_active: Mapped[bool] = mapped_column(default=True)
