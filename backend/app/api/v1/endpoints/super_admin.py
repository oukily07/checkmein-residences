"""Super admin endpoints — residence management, password resets, service toggle.

All endpoints here are protected by ``require_role(StaffRole.SUPER_ADMIN)``
so only a user with ``super_admin`` role in ``staff_profiles`` can access
them. There is no self-service way to become super admin; the first super
admin must be created directly in the database (or via the onboard script
then manually updated).

Available operations:
    - List all residences with usage stats
    - Enable/disable a residence (service toggle for non-payment, etc.)
    - Send a password-reset email to a residence's admin(s)
    - Create a new residence + its first admin account (API version of the
      ``scripts/onboard_residence.py`` script)
"""

from __future__ import annotations

import logging
import uuid
from datetime import datetime, timedelta, timezone

logger = logging.getLogger(__name__)

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from app.api.deps import clear_profile_cache, get_current_user, require_role
from app.core.config import settings
from app.core.supabase_client import SupabaseConfigError, get_supabase_admin
from app.db.session import get_db
from app.models.checkin import CheckIn
from app.models.residence import Residence
from app.models.room import Room
from app.models.staff_profile import StaffProfile, StaffRole
from app.schemas.auth import CurrentUser, StaffInviteRequest
from app.schemas.super_admin import (
    CreateResidencePayload,
    CreateResidenceResult,
    ResidenceListItem,
    ResidenceListOut,
    ResetPasswordResult,
    ToggleServicePayload,
    ToggleServiceResult,
)
from app.services import staff_service
from app.services.email_service import EmailError, extract_action_link, send_admin_reset_password_email

router = APIRouter(dependencies=[Depends(require_role(StaffRole.SUPER_ADMIN))])


# ── List all residences ───────────────────────────────────────────────


@router.get("/residences", response_model=ResidenceListOut)
def list_residences(
    db: Session = Depends(get_db),
    _super: CurrentUser = Depends(get_current_user),
):
    """Return every residence with live counts — admins, rooms, and check-ins
    in the last 24 hours. Useful for the super admin dashboard overview."""
    residences = db.query(Residence).order_by(Residence.created_at.desc()).all()
    cutoff = datetime.now(timezone.utc) - timedelta(hours=24)

    items: list[ResidenceListItem] = []
    for r in residences:
        admin_count = (
            db.query(StaffProfile)
            .filter(StaffProfile.residence_id == r.id, StaffProfile.role == StaffRole.ADMIN, StaffProfile.is_active.is_(True))
            .count()
        )
        room_count = db.query(Room).filter(Room.residence_id == r.id).count()
        checkin_count_24h = db.query(CheckIn).filter(CheckIn.residence_id == r.id, CheckIn.created_at >= cutoff).count()

        items.append(
            ResidenceListItem(
                id=r.id,
                name=r.name,
                is_active=r.is_active,
                logo_url=r.logo_url,
                admin_count=admin_count,
                room_count=room_count,
                checkin_count_24h=checkin_count_24h,
                created_at=r.created_at,
            )
        )

    return ResidenceListOut(residences=items, total=len(items))


# ── Create residence + first admin ───────────────────────────────────


@router.post("/residences", response_model=CreateResidenceResult, status_code=status.HTTP_201_CREATED)
def create_residence(
    payload: CreateResidencePayload,
    db: Session = Depends(get_db),
    _super: CurrentUser = Depends(get_current_user),
):
    """Create a new residence and invite its first admin in one call.

    Mirrors the ``scripts/onboard_residence.py`` logic so you can do the same
    thing from the super admin dashboard without SSH access.

    L'invitation passe par ``staff_service.invite_staff_member`` (le même
    service que ``POST /auth/staff/invite``) : il est résilient à l'email déjà
    enregistré chez Supabase — au lieu de planter sur « User already
    registered », il rattache le compte existant à la nouvelle résidence."""
    residence = Residence(name=payload.residence_name, is_active=True)
    db.add(residence)
    db.flush()

    try:
        outcome = staff_service.invite_staff_member(
            db,
            residence.id,
            StaffInviteRequest(
                email=payload.admin_email,
                full_name=payload.admin_full_name,
                role=StaffRole.ADMIN,
                residence_id=residence.id,
            ),
        )
    except SupabaseConfigError as exc:
        # La résidence a déjà été flushée — on n'a pas encore commité, l'échec
        # Supabase ne laisse aucune ligne en base. Erreur claire au lieu d'un 500 muet.
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=str(exc),
        ) from exc

    return CreateResidenceResult(
        residence_id=residence.id,
        residence_name=residence.name,
        admin_user_id=outcome.profile.id,
        admin_email=payload.admin_email,
        email_sent=outcome.email_sent,
        email_note=outcome.note,
    )


# ── Toggle residence service (enable/disable) ────────────────────────


@router.patch("/residences/{residence_id}/toggle-service", response_model=ToggleServiceResult)
def toggle_residence_service(
    residence_id: uuid.UUID,
    payload: ToggleServicePayload,
    db: Session = Depends(get_db),
    _super: CurrentUser = Depends(get_current_user),
):
    """Enable or disable a residence's service.

    When a residence is disabled (``is_active = false``):
        - The guest welcome page (``/r/{code}``) still resolves — we
          block at check-in start instead, so guests don't get a 404 on
          the QR; they see a "service temporarily unavailable" message.
        - Staff dashboard login still works (Supabase Auth is independent)
          but API endpoints that require ``get_current_residence_id()`` should
          check residence.is_active.  This is enforced inside the guest-facing
          check-in start endpoint.
    """
    residence = db.query(Residence).filter(Residence.id == residence_id).first()
    if not residence:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Residence not found")

    residence.is_active = payload.is_active
    db.commit()
    db.refresh(residence)

    # La suspension doit couper les endpoints du dashboard à la requête
    # suivante — on vide le cache de profils (qui embarque residence_is_active).
    clear_profile_cache()

    return ToggleServiceResult(
        residence_id=residence.id,
        residence_name=residence.name,
        is_active=residence.is_active,
    )


# ── Reset password for a residence admin ─────────────────────────────


@router.post("/residences/{residence_id}/reset-password", response_model=list[ResetPasswordResult])
def reset_residence_admin_password(
    residence_id: uuid.UUID,
    db: Session = Depends(get_db),
    _super: CurrentUser = Depends(get_current_user),
):
    """Send a password-recovery email to every active admin of the
    given residence.

    Uses Supabase ``generate_link(type='recovery', ...)`` to build the reset
    link, then sends a BRANDED email via Resend. IMPORTANT : l'Admin API
    ``generate_link`` ne fait PAS partir d'email Supabase (source GoTrue
    ``internal/api/mail.go``) — sans cet envoi Resend, le reset ne faisait
    RIEN (bug silencieux, corrigé ici).

    If an admin's email is unreachable, a super admin can also use the
    Supabase Dashboard directly (Authentication → Users → the user →
    "Force password reset").
    """
    residence = db.query(Residence).filter(Residence.id == residence_id).first()
    if not residence:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Residence not found")

    admins = (
        db.query(StaffProfile)
        .filter(
            StaffProfile.residence_id == residence_id,
            StaffProfile.role == StaffRole.ADMIN,
            StaffProfile.is_active.is_(True),
        )
        .all()
    )
    if not admins:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="No active admins found for this residence")

    try:
        supabase = get_supabase_admin()
    except SupabaseConfigError as exc:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=str(exc),
        ) from exc
    results: list[ResetPasswordResult] = []

    for admin in admins:
        # We need the email — it's not stored in staff_profiles (Supabase
        # Auth owns it). Fetch from Supabase Auth directly.
        try:
            user = supabase.auth.admin.get_user_by_id(str(admin.id))
            email = user.user.email or ""
        except Exception:
            email = ""

        if not email:
            results.append(
                ResetPasswordResult(user_id=admin.id, email="", email_sent=False)
            )
            continue

        # Génère le lien de récupération puis envoie un email BRANDÉ via Resend.
        # L'Admin API generate_link ne fait PAS partir d'email Supabase — c'est
        # cet envoi Resend qui est l'email réel du reset. NOTE : la signature
        # gotrue exige un dict et redirect_to est requis — sinon le lien retombe
        # sur la racine du site et /reset-password n'est jamais atteint.
        try:
            result = supabase.auth.admin.generate_link(
                {
                    "type": "recovery",
                    "email": email,
                    "options": {"redirect_to": f"{settings.FRONTEND_URL}/reset-password"},
                }
            )
            reset_url = extract_action_link(result)
            if not reset_url:
                results.append(ResetPasswordResult(user_id=admin.id, email=email, email_sent=False))
                continue
            send_admin_reset_password_email(
                to_email=email,
                reset_url=reset_url,
                full_name=admin.full_name,
                residence_name=residence.name,
            )
            results.append(ResetPasswordResult(user_id=admin.id, email=email, email_sent=True))
        except EmailError as exc:
            logger.error("Email de reset pour %s ÉCHOUÉ (aucun email Supabase ne compense) : %s", email, exc)
            results.append(ResetPasswordResult(user_id=admin.id, email=email, email_sent=False))
        except Exception:
            results.append(ResetPasswordResult(user_id=admin.id, email=email, email_sent=False))

    return results
