import uuid

from sqlalchemy.orm import Session

from app.core.supabase_client import get_supabase_admin
from app.models.staff_profile import StaffProfile, StaffRole
from app.schemas.auth import StaffInviteRequest


def invite_staff_member(db: Session, residence_id: uuid.UUID, payload: StaffInviteRequest) -> StaffProfile:
    """Sends a Supabase Auth invite email (sets a password on first login)
    and pre-creates the staff_profiles row so the account has the right
    hotel/role attached the moment they accept. Requires the service role
    key — this must only ever be called from an authenticated
    hotel_admin-scoped endpoint, never exposed publicly."""
    admin = get_supabase_admin()

    result = admin.auth.admin.invite_user_by_email(
        payload.email,
        {"data": {"full_name": payload.full_name}},
    )
    new_user_id = uuid.UUID(result.user.id)

    profile = StaffProfile(
        id=new_user_id,
        residence_id=residence_id,
        email=payload.email,
        hashed_password="supabase-auth",
        full_name=payload.full_name,
        role=payload.role,
    )
    db.add(profile)
    db.commit()
    db.refresh(profile)
    return profile
