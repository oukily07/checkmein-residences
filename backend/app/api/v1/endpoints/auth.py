import uuid

from fastapi import APIRouter, Depends, HTTPException, status

from app.api.deps import get_current_user, require_role
from app.core.supabase_client import SupabaseConfigError
from app.db.session import get_db
from app.models.staff_profile import StaffProfile, StaffRole
from app.schemas.auth import CurrentUser, InviteResult, StaffInviteRequest
from app.services import staff_service
from sqlalchemy.orm import Session

router = APIRouter()


@router.get("/me", response_model=CurrentUser)
def get_me(current_user: CurrentUser = Depends(get_current_user)):
    """Frontend calls this right after Supabase login to get role +
    residence_id — Supabase's own session doesn't know about either."""
    return current_user


@router.post("/staff/invite", response_model=InviteResult)
def invite_staff(
    payload: StaffInviteRequest,
    _super=Depends(require_role(StaffRole.SUPER_ADMIN)),
    db: Session = Depends(get_db),
):
    """Inviter un membre du staff — RÉSERVÉ au super admin.

    Décision produit : un host (``admin``) ne peut pas ajouter de staff /
    équipe ; seul le panneau super admin (backend) peut inviter, et doit
    viser explicitement une résidence (``payload.residence_id``). Un host
    qui tenterait cet appel obtient 403.

    La réponse expose ``email_sent`` : l'email brandé n'est PAS envoyé si la
    config Resend est invalide (ou si le compte est déjà actif) — le frontend
    doit le montrer, pas prétendre que l'invitation est partie.
    """
    if not payload.residence_id:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="residence_id is required for a super-admin invite")
    try:
        outcome = staff_service.invite_staff_member(db, payload.residence_id, payload)
    except SupabaseConfigError as exc:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=str(exc),
        ) from exc
    return InviteResult(
        id=outcome.profile.id,
        email=payload.email,
        role=outcome.profile.role,
        residence_id=outcome.profile.residence_id,
        email_sent=outcome.email_sent,
        note=outcome.note,
    )


@router.get("/staff", response_model=list[CurrentUser])
def list_staff(
    residence_id: uuid.UUID,
    _super=Depends(require_role(StaffRole.SUPER_ADMIN)),
    db: Session = Depends(get_db),
):
    """Lister le staff d'une résidence — RÉSERVÉ au super admin (voir
    la décision produit ci-dessus). ``residence_id`` passé en query param."""
    profiles = db.query(StaffProfile).filter(StaffProfile.residence_id == residence_id, StaffProfile.is_active.is_(True)).all()
    # email isn't stored locally (Supabase Auth owns it) — left blank here;
    # fetch via admin.auth.admin.get_user_by_id if the dashboard needs to
    # display it, or denormalize email onto staff_profiles via the signup
    # trigger if this becomes a hot path.
    return [CurrentUser(id=p.id, email="", role=p.role, residence_id=p.residence_id) for p in profiles]
