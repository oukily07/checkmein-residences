import time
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

# Cache court (30 s) du profil staff + statut de la résidence, pour éviter une
# requête DB par requête HTTP sur le dashboard (qui en fait ~10 au chargement).
# Le JWT est TOUJOURS décodé et vérifié (signature ES256 + exp) à chaque requête
# — on ne cache que le lookup profile→résidence, pas l'authentification. La
# fenêtre de 30 s est sans impact pour un staff actif ; la suspension d'une
# résidence passe par `toggle_residence_service`, qui vide ce cache de façon
# synchrone → la coupure est effective à la requête suivante.
_PROFILE_CACHE_TTL_S = 30.0
_profile_cache: dict[uuid.UUID, tuple[float, CurrentUser]] = {}


def clear_profile_cache() -> None:
    """Vide le cache de profils — appelé quand un staff ou une résidence change
    (toggle de service, désactivation d'un staff, changement de rôle)."""
    _profile_cache.clear()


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

    cached = _profile_cache.get(user_uuid)
    if cached is not None and time.monotonic() - cached[0] < _PROFILE_CACHE_TTL_S:
        return cached[1]

    # Profil + résidence en UNE requête (OUTER JOIN : un staff sans résidence —
    # super_admin — doit toujours résoudre son profil). La requête séparée
    # Residence de get_current_residence_id est ainsi éliminée (~80 ms/requête).
    row = (
        db.query(StaffProfile, Residence)
        .outerjoin(Residence, Residence.id == StaffProfile.residence_id)
        .filter(StaffProfile.id == user_uuid, StaffProfile.is_active.is_(True))
        .first()
    )
    if row is None or row[0] is None:
        # Token is valid (Supabase Auth accepted the login) but no
        # staff_profiles row exists yet — happens if the signup trigger
        # hasn't run or this user was never invited as staff.
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="No staff profile found for this account")
    profile, residence = row

    user = CurrentUser(
        id=profile.id,
        email=email or "",
        role=profile.role,
        residence_id=profile.residence_id,
        residence_is_active=residence.is_active if residence is not None else None,
    )
    _profile_cache[user_uuid] = (time.monotonic(), user)
    return user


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

    # Statut lu depuis le profil joint dans get_current_user (0 requête en
    # prod). Le repli requête directe ne sert que pour les chemins qui
    # bypassent get_current_user (fakes de test) — en prod residence_is_active
    # est toujours posé par get_current_user.
    is_active = current_user.residence_is_active
    if is_active is None:
        residence = db.query(Residence).filter(Residence.id == current_user.residence_id).first()
        if not residence:
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Residence not found for this account")
        is_active = residence.is_active
    if not is_active:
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
