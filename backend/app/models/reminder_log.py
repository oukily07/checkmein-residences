import enum
import uuid

from sqlalchemy import Enum, ForeignKey
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base
from app.models.mixins import TimestampMixin, UUIDPKMixin


class ReminderType(str, enum.Enum):
    BREAKFAST = "breakfast"
    LUNCH = "lunch"
    DINNER = "dinner"
    CHECKOUT = "checkout"
    GYM = "gym"


class ReminderLog(UUIDPKMixin, TimestampMixin, Base):
    """One row per reminder actually sent to a guest for a given stay.

    Exists purely so the scheduler (not built yet — see
    app/services/reminder_service.py) can ask "did check-in X already get
    its breakfast reminder today?" instead of re-sending on every poll.
    Without this, a job that runs every 15 minutes would spam the guest
    every 15 minutes during the reminder window instead of once.

    Unique on (check_in_id, reminder_type, reminder_date) once the
    scheduler lands — for now this table just exists and stays empty.
    """

    __tablename__ = "reminder_logs"

    residence_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("residences.id"), nullable=False, index=True)
    check_in_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("check_ins.id"), nullable=False, index=True)

    reminder_type: Mapped[ReminderType] = mapped_column(Enum(ReminderType), nullable=False)
    # calendar date (YYYY-MM-DD) this reminder was for — a multi-night stay
    # gets a fresh breakfast reminder each morning, so the uniqueness key
    # needs the date, not just (check_in_id, reminder_type)
    reminder_date: Mapped[str] = mapped_column(nullable=False)

    provider_message_id: Mapped[str | None] = mapped_column()
