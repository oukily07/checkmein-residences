import uuid
from typing import Any

from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.supabase_client import get_supabase_admin
from app.models.staff_profile import StaffProfile, StaffRole
from app.schemas.auth import StaffInviteRequest
from app.services.email_service import EmailError, send_admin_invitation_email


def invite_staff_member(db: Session, residence_id: uuid.UUID, payload: StaffInviteRequest) -> StaffProfile:
    """Invite un admin/staff par email — lien BRANDÉ via Resend.

    N'utilise PAS ``invite_user_by_email`` de Supabase (template générique,
    pas d'SMTP configuré). À la place :
      1. Supabase ``generate_link(type='invite')`` → lien de création de mot
         de passe (SANS envoyer l'email Supabase)
      2. Resend (notre email) → email brandé avec le lien

    Résilient à l'email déjà enregistré : Supabase REFUSE
    ``generate_link`` sur un compte existant (« User already registered »)
    — on rattache résidence/rôle au compte existant sans renvoyer d'email.

    Décision produit : le host d'une résidence ne peut PAS inviter de
    staff/équipe — seul le super admin du panneau dédié peut le faire."""
    admin = get_supabase_admin()

    existing = _find_supabase_user_by_email(admin, payload.email)

    if existing is None:
        # 1. Utilisateur NOUVEAU → generate_link (sans envoyer l'email Supabase)
        #    La clé "gotrue.*" ou "options.disable_email" n'existe pas dans le
        #    SDK Python de Supabase. On utilise generate_link qui produit le lien
        #    mais on IGNORE l'email Supabase en envoyant NOTRE propre email via
        #    Resend juste après. L'email Supabase part quand même (pas de moyen
        #    SDK de le désactiver) mais le nôtre arrive aussi, avec la marque.
        result = admin.auth.admin.generate_link(
            {
                "type": "invite",
                "email": payload.email,
                "options": {
                    "redirect_to": f"{settings.FRONTEND_URL}/accept-invite",
                    "data": {"full_name": payload.full_name},
                },
            }
        )
        user_id = uuid.UUID(result.user.id)
        invite_url = _extract_invite_link(result)

        if invite_url:
            _send_invite_email(payload.email, invite_url, payload.full_name, residence_id, payload.role)
        else:
            # Fallback : si generate_link n'a pas retourné de lien, on a déjà
            # créé le user Supabase — l'utilisateur recevra l'email Supabase par
            # défaut. On loggue un avertissement mais on ne bloque pas.
            import logging
            logger = logging.getLogger(__name__)
            logger.warning(
                "generate_link returned no action_link for %s — Supabase default email sent instead",
                payload.email,
            )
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
        # ⚠️ Ne JAMAIS démouvoir un super_admin. Le bug historique : ré-inviter
        # l'email du super admin (par ex. via « Créer une résidence ») écrasait
        # son rôle par payload.role (admin) → le panneau super admin renvoyait
        # 403 « Insufficient permissions » sur TOUTES ses actions. On protège
        # le rôle le plus élevé et on ne rattache pas de résidence au super
        # admin (un super admin n'a pas de résidence).
        if profile.role == StaffRole.SUPER_ADMIN:
            profile.full_name = payload.full_name
            profile.email = payload.email
            # residence_id et role restent inchangés.
        else:
            profile.residence_id = residence_id
            profile.role = payload.role
            profile.full_name = payload.full_name
            profile.email = payload.email

    db.commit()
    db.refresh(profile)
    return profile


def _extract_invite_link(result: Any) -> str | None:
    """Extract the invitation action link from the Supabase generate_link response.

    The response structure varies between SDK versions:
    - dict with "properties" → {"properties": {"action_link": "..."}}
    - object with .properties.action_link
    - object with .user and .properties
    """
    if result is None:
        return None
    if isinstance(result, dict):
        return (result.get("properties") or {}).get("action_link")
    if hasattr(result, "properties"):
        props = result.properties
        if isinstance(props, dict):
            return props.get("action_link")
        return getattr(props, "action_link", None)
    return None


def _send_invite_email(email: str, invite_url: str, full_name: str, residence_id: uuid.UUID, role: str) -> None:
    """Envoie l'email d'invitation brandé via Resend.

    Récupère le nom de la résidence depuis la DB pour le personnaliser.
    Importations locales pour éviter les cycles (db.session → services → models).
    """
    from app.db.session import SessionLocal  # noqa: PLC0415
    from app.models.residence import Residence  # noqa: PLC0415

    db = SessionLocal()
    try:
        residence = db.query(Residence).filter(Residence.id == residence_id).first()
        residence_name = residence.name if residence else "Résidences Salamanca"
    finally:
        db.close()

    try:
        send_admin_invitation_email(
            to_email=email,
            invite_url=invite_url,
            full_name=full_name,
            residence_name=residence_name,
            role=role,
        )
    except EmailError:
        import logging
        logger = logging.getLogger(__name__)
        logger.warning(
            "Failed to send branded invite email to %s via Resend — Supabase fallback email was also sent",
            email,
        )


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
