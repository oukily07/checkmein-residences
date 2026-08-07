import uuid

from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.supabase_client import get_supabase_admin
from app.models.staff_profile import StaffProfile, StaffRole
from app.schemas.auth import StaffInviteRequest


def invite_staff_member(db: Session, residence_id: uuid.UUID, payload: StaffInviteRequest) -> StaffProfile:
    """Sends a Supabase Auth invite email (sets a password on first login)
    and pre-creates the staff_profiles row so the account has the right
    residence/role attached the moment they accept. Requires the service role
    key — this must only ever be called from an authenticated
    super-admin-scoped endpoint, never exposed publicly.

    Résilient à l'email déjà enregistré : Supabase REFUSE
    ``invite_user_by_email`` sur un compte existant (« User already
    registered ») — c'est ce qui faisait échouer l'invitation du dashboard
    super admin (l'email de l'admin de démo, ou un compte déjà créé). Au lieu
    de planter, on rattache résidence/rôle au compte existant (et on
    rafraîchit son ``full_name``). Pour un email neuf, le comportement est
    inchangé : email d'invitation Supabase + création du profil.

    Décision produit : le host d'une résidence ne peut PAS inviter de
    staff/équipe — seul le super admin du panneau dédié peut le faire."""
    admin = get_supabase_admin()

    existing = _find_supabase_user_by_email(admin, payload.email)
    if existing is None:
        result = admin.auth.admin.invite_user_by_email(
            payload.email,
            {
                "data": {"full_name": payload.full_name},
                # Le lien de l'email d'invitation doit atterrir sur la page
                # d'acceptation (création du mot de passe), pas sur la racine du site.
                "redirect_to": f"{settings.FRONTEND_URL}/accept-invite",
            },
        )
        user_id = uuid.UUID(result.user.id)
    else:
        user_id = uuid.UUID(existing.id)
        try:
            # Compte existant : pas d'email d'invitation à renvoyer (le compte
            # se connecte déjà) — on rafraîchit juste le nom. Non bloquant si
            # l'update échoue : l'essentiel est le rattachement résidence/rôle.
            admin.auth.admin.update_user_by_id(
                str(user_id),
                {"user_metadata": {"full_name": payload.full_name}},
            )
        except Exception:
            pass

    # UPSERT du profil : le profil peut déjà exister (ré-invitation de
    # l'admin de démo, changement d'affectation) — on met à jour au lieu de
    # planter sur un doublon.
    profile = db.get(StaffProfile, user_id)
    if profile is None:
        profile = StaffProfile(
            id=user_id,
            residence_id=residence_id,
            email=payload.email,
            hashed_password="supabase-auth",
            full_name=payload.full_name,
            role=payload.role,
        )
        db.add(profile)
    else:
        profile.residence_id = residence_id
        profile.role = payload.role
        profile.full_name = payload.full_name
        profile.email = payload.email

    db.commit()
    db.refresh(profile)
    return profile


def _find_supabase_user_by_email(admin, email: str):
    """Cherche un utilisateur Supabase Auth par email.

    L'Admin API n'expose pas de lookup direct par email — on liste par pages
    et on filtre en minuscules. Le nombre d'utilisateurs Auth d'une résidence
    est minuscule (quelques admins), 3 pages × 200 suffisent largement."""
    email = email.lower()
    for page in (1, 2, 3):
        users = admin.auth.admin.list_users(page=page, per_page=200)
        if not users:
            break
        for u in users:
            if (u.email or "").lower() == email:
                return u
    return None
