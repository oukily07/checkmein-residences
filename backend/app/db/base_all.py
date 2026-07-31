# Import all models here so Alembic autogenerate picks them up.
from app.db.base import Base  # noqa
from app.models.residence import Residence  # noqa
from app.models.staff_profile import StaffProfile  # noqa
from app.models.room import Room  # noqa
from app.models.guest import Guest  # noqa
from app.models.checkin import CheckIn  # noqa
from app.models.identity_document import IdentityDocument  # noqa
from app.models.signature import Signature  # noqa
from app.models.message import MessageThread, Message  # noqa
# audit_log — table exists but model removed (dead code, never written to)
# reminder_log — table exists but model removed (dead code, never written to)
