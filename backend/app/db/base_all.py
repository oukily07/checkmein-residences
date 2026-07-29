# Import all models here so Alembic autogenerate picks them up.
from app.db.base import Base  # noqa
from app.models.residence import Residence  # noqa
from app.models.staff_profile import StaffProfile  # noqa
from app.models.room import Room  # noqa
from app.models.qrcode import QRCode  # noqa
from app.models.guest import Guest  # noqa
from app.models.checkin import CheckIn  # noqa
from app.models.identity_document import IdentityDocument  # noqa
from app.models.signature import Signature  # noqa
from app.models.audit_log import AuditLog  # noqa
from app.models.message import MessageThread, Message  # noqa
from app.models.reminder_log import ReminderLog  # noqa
