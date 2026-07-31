import uuid

from pydantic import BaseModel

from app.models.staff_profile import StaffRole


class CurrentUser(BaseModel):
    id: uuid.UUID
    email: str
    role: StaffRole
    residence_id: uuid.UUID | None


class StaffInviteRequest(BaseModel):
    """Residence admin invites a staff member by email. Backend calls
    Supabase Auth Admin API to send the invite, then creates the
    staff_profiles row so the account has a role/residence as soon as they
    accept."""
    email: str
    full_name: str
    role: StaffRole = StaffRole.STAFF
