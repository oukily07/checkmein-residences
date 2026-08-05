import uuid

from fastapi import Depends, HTTPException, status
from fastapi.security import OAuth2PasswordBearer
from sqlalchemy.orm import Session

from app.core.security import JWTError, decode_supabase_token
from app.db.session import get_db
from app.models.residence import Residence
from app.models.staff_profile import StaffProfile, StaffRole
from app.schemas.auth import CurrentUser

# tokenUrl is unused for actual token issuance now (Supabase issues tokens
# via supabase-js on the frontend) — kept only so FastAPI's OpenAPI docs
# render an auth flow. See frontend/lib/supabase.ts for real login.
oauth2_scheme = OAuth2PasswordBearer(tokenUrl="/api/v1/auth/login", auto_error=False)


def get_current_user(token: str | None = Depends(oauth2_scheme), db: Session = Depends(get_db)) -> CurrentUser:
    if not token:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Missing bearer token")

    try:
        payload = decode_supabase_token(token)
    except JWTError:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid or expired token")

    user_id = payload.get("sub")
    email = payload.get("email")
    if not user_id:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Malformed token")

    # ``sub`` vient du token — il peut être un string non-UUID forgé à la main.
    # Un ValueError ici ferait un 500 ; on renvoie une 401 propre à la place.
    try:
        user_uuid = uuid.UUID(user_id)
    except (ValueError, TypeError):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Malformed token")

    profile = db.query(StaffProfile).filter(StaffProfile.id == user_uuid, StaffProfile.is_active.is_(True)).first()
    if not profile:
        # Token is valid (Supabase Auth accepted the login) but no
        # staff_profiles row exists yet — happens if the signup trigger
        # hasn't run or this user was never invited as staff.
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="No staff profile found for this account")

    return CurrentUser(id=profile.id, email=email or "", role=profile.role, residence_id=profile.residence_id)


def get_current_residence_id(current_user: CurrentUser = Depends(get_current_user), db: Session = Depends(get_db)) -> uuid.UUID:
    """Every tenant-scoped endpoint depends on this instead of accepting
    residence_id from the request — closes the door on cross-tenant access via
    a forged/edited client parameter.

    Vérifie aussi que la résidence est ACTIVE (``is_active``) : le toggle
    service (`super_admin.py`) désactive une résidence pour non-paiement, et
    tous les endpoints du dashboard doivent alors être coupés. Cette garde
    était annoncée « côté check-in start » (endpoint supprimé) mais n'était
    appliquée nulle part — sans elle, une résidence désactivée restait 100 %
    opérationnelle pour son staff.
    """
    if current_user.role == StaffRole.SUPER_ADMIN:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Super admin must specify a target residence explicitly (not implemented in this scaffold)",
        )
    if not current_user.residence_id:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="User is not attached to a residence")

    residence = db.query(Residence).filter(Residence.id == current_user.residence_id).first()
    if not residence:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Residence not found for this account")
    if not residence.is_active:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Cette résidence est temporairement suspendue — service indisponible",
        )
    return current_user.residence_id


def require_role(*roles: StaffRole):
    def _check(current_user: CurrentUser = Depends(get_current_user)) -> CurrentUser:
        if current_user.role not in roles:
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Insufficient permissions")
        return current_user

    return _check
