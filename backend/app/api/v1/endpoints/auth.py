from fastapi import APIRouter, Depends

from app.api.deps import get_current_residence_id, get_current_user, require_role
from app.db.session import get_db
from app.models.staff_profile import StaffProfile, StaffRole
from app.schemas.auth import CurrentUser, StaffInviteRequest
from app.services import staff_service
from sqlalchemy.orm import Session

router = APIRouter()


@router.get("/me", response_model=CurrentUser)
def get_me(current_user: CurrentUser = Depends(get_current_user)):
    """Frontend calls this right after Supabase login to get role +
    residence_id — Supabase's own session doesn't know about either."""
    return current_user


@router.post("/staff/invite", response_model=CurrentUser)
def invite_staff(
    payload: StaffInviteRequest,
    residence_id=Depends(get_current_residence_id),
    _admin=Depends(require_role(StaffRole.ADMIN)),
    db: Session = Depends(get_db),
):
    profile = staff_service.invite_staff_member(db, residence_id, payload)
    return CurrentUser(id=profile.id, email=payload.email, role=profile.role, residence_id=profile.residence_id)


@router.get("/staff", response_model=list[CurrentUser])
def list_staff(
    residence_id=Depends(get_current_residence_id),
    _admin=Depends(require_role(StaffRole.ADMIN)),
    db: Session = Depends(get_db),
):
    profiles = db.query(StaffProfile).filter(StaffProfile.residence_id == residence_id, StaffProfile.is_active.is_(True)).all()
    # email isn't stored locally (Supabase Auth owns it) — left blank here;
    # fetch via admin.auth.admin.get_user_by_id if the dashboard needs to
    # display it, or denormalize email onto staff_profiles via the signup
    # trigger if this becomes a hot path.
    return [CurrentUser(id=p.id, email="", role=p.role, residence_id=p.residence_id) for p in profiles]
