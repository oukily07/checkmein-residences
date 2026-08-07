import logging
import uuid
from typing import NamedTuple

from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.supabase_client import get_supabase_admin
from app.models.staff_profile import StaffProfile, StaffRole
from app.schemas.auth import StaffInviteRequest
from app.services.email_service import EmailError, extract_action_link, send_admin_invitation_email

logger = logging.getLogger(__name__)


class InviteOutcome(NamedTuple):
    """Résultat de l'invitation — profil + statut d'envoi de l'email brandé.

    ``email_sent`` est FAUX quand l'email n'est pas parti (config Resend
    manquante/incorrecte, compte déjà actif…) : le frontend doit l'afficher
    au lieu de faire croire à un envoi. ``note`` porte le détail actionnable.
    """
    profile: StaffProfile
    email_sent: bool
    note: str | None = None


def invite_staff_member(db: Session, residence_id: uuid.UUID, payload: StaffInviteRequest) -> InviteOutcome:
    """Invite un admin/staff par email — lien BRANDÉ via Resend.

    N'utilise PAS ``invite_user_by_email`` de Supabase (template générique).
    À la place :
      1. Supabase ``generate_link(type='invite')`` → lien de création de mot
         de passe. IMPORTANT : ``generate_link`` (Admin API) ne fait PAS
         partir d'email Supabase — il retourne le lien pour que NOUS
         l'envoyions (source GoTrue ``internal/api/mail.go``).
      2. Resend (notre email) → email brandé avec le lien.

    L'envoi d'email est SURFACÉ : ``InviteOutcome.email_sent`` est FAUX si
    l'email n'est pas parti (config Resend manquante/incorrecte) et
    ``note`` explique pourquoi. Le frontend affiche le vrai résultat au lieu
    de faire croire à un envoi.

    Compte déjà actif (``confirmed_at`` renseigné) : rattaché à la résidence
    SANS renvoyer d'email (il se connecte déjà). Compte créé par une
    invitation précédente mais jamais confirmé (email initial non arrivé) :
    ``generate_link`` régénère un lien → on renvoie l'email brandé (retry
    après correction de la config Resend).

    Décision produit : le host d'une résidence ne peut PAS inviter de
    staff/équipe — seul le super admin du panneau dédié peut le faire."""
    admin = get_supabase_admin()

    existing = _find_supabase_user_by_email(admin, payload.email)
    # Un compte "existant" avec confirmed_at NULL a été créé par un
    # generate_link mais n'a jamais activé le compte → on (re)génère un lien
    # et on renvoie l'email. Seul un compte DÉJÀ actif (confirmed_at) est
    # rattaché sans email.
    needs_invite_email = existing is None or not existing.confirmed_at

    if needs_invite_email:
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
        invite_url = extract_action_link(result)

        if invite_url:
            email_sent, email_error = _send_invite_email(
                payload.email, invite_url, payload.full_name, residence_id, payload.role
            )
            note = None if email_sent else (
                "Compte créé mais l'email d'invitation a échoué : "
                f"{email_error} — vérifiez RESEND_API_KEY et RESEND_FROM_EMAIL sur Railway."
            )
        else:
            # generate_link a créé le user mais n'a pas retourné de lien —
            # et il n'enverra AUCUN email (Admin API). L'invité n'aurait donc
            # aucun moyen d'activer son compte : on le signale explicitement.
            email_sent = False
            note = (
                "Compte créé mais generate_link n'a pas retourné de lien "
                "— aucune invitation envoyée (Supabase n'envoie pas l'email automatiquement)."
            )
    else:
        user_id = uuid.UUID(existing.id)
        try:
            # Compte déjà actif : pas d'email d'invitation à renvoyer (le
            # compte se connecte déjà) — on rafraîchit juste le nom. Non
            # bloquant si l'update échoue : l'essentiel est le rattachement.
            admin.auth.admin.update_user_by_id(
                str(user_id),
                {"user_metadata": {"full_name": payload.full_name}},
            )
        except Exception:
            pass
        email_sent = False
        note = "Compte déjà actif — rattaché à la résidence, aucune invitation envoyée."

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
    return InviteOutcome(profile=profile, email_sent=email_sent, note=note)


def _send_invite_email(email: str, invite_url: str, full_name: str, residence_id: uuid.UUID, role: str) -> tuple[bool, str | None]:
    """Envoie l'email d'invitation brandé via Resend.

    Récupère le nom de la résidence depuis la DB pour le personnaliser.
    Importations locales pour éviter les cycles (db.session → services → models).

    Returns:
        (True, None) si l'email est parti ; (False, raison) sinon. L'échec est
        LOGGUÉ à ERROR : generate_link n'envoie AUCUN email Supabase, donc un
        échec ici = l'invité ne reçoit RIEN.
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
        return True, None
    except EmailError as exc:
        logger.error(
            "Email d'invitation pour %s ÉCHOUÉ — generate_link n'envoie aucun "
            "email Supabase, donc AUCUNE invitation n'est partie. Raison : %s",
            email,
            exc,
        )
        return False, str(exc)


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
