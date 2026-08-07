import uuid

from pydantic import BaseModel, EmailStr, Field, field_validator

from app.models.staff_profile import StaffRole


class CurrentUser(BaseModel):
    id: uuid.UUID
    email: str
    role: StaffRole
    residence_id: uuid.UUID | None
    # Statut de la résidence lu en une seule requête jointe (voir deps.py) —
    # None si le staff n'a pas de résidence ou si la valeur n'est pas chargée
    # (fakes de test). Évite une requête Residence par requête HTTP.
    residence_is_active: bool | None = None


class InviteResult(BaseModel):
    """Réponse d'une invitation admin/staff.

    ``email_sent`` dit la VÉRITÉ sur l'envoi de l'email brandé : un compte
    peut être créé/rattaché alors que l'email n'est pas parti (config Resend
    manquante/incorrecte, ou compte déjà actif). ``note`` porte le détail
    actionnable que le frontend affiche.
    """
    id: uuid.UUID
    email: str
    role: StaffRole
    residence_id: uuid.UUID | None
    email_sent: bool
    note: str | None = None


class StaffInviteRequest(BaseModel):
    """Super admin invites a staff member / residence admin by email.
    Backend calls Supabase Auth Admin API to send the invite, then creates
    the staff_profiles row so the account has a role/residence as soon as
    they accept.

    Décision produit : UN host par résidence, le host ne peut PAS ajouter
    de staff/équipe. Ce endpoint est donc réservé au ``super_admin`` (le
    host, rôle ``admin``, obtient 403). Le ``residence_id`` cible est passé
    dans le payload (un super admin n'est rattaché à aucune résidence).

    Rôle plafonné à ``admin``/``staff`` : personne ne peut créer un
    ``super_admin`` par ce endpoint — seule une création directe en base le
    permet.
    """
    email: EmailStr = Field(..., max_length=255)
    full_name: str = Field(..., min_length=1, max_length=255)
    role: StaffRole = StaffRole.STAFF
    residence_id: uuid.UUID | None = Field(
        default=None,
        description="Résidence cible — obligatoire (super admin sans residence_id).",
    )

    @field_validator("role")
    @classmethod
    def _role_cannot_be_super_admin(cls, role: StaffRole) -> StaffRole:
        if role == StaffRole.SUPER_ADMIN:
            raise ValueError("super_admin can only be assigned by the super admin panel — not via staff invite")
        return role
