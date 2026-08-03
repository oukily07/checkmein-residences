#!/usr/bin/env python3
"""Onboard a residence host (admin) in one shot — méthode 1 (invitation email).

Le host reçoit un email Supabase Auth, choisit SON propre mot de passe,
accepte l'invitation et accède au dashboard avec le rôle ``admin`` rattaché
à la résidence.

Usage (from the backend/ directory):

    # Résidence existante (recherchée par nom — pas de doublon) :
    python -m scripts.onboard_residence "Résidences Salamanca" host@email.com "Host Full Name"

    # Rattacher explicitement l'admin à une résidence par UUID :
    python -m scripts.onboard_residence "Résidences Salamanca" host@email.com "Host Full Name" --residence-id <uuid>

    # Nouvelle résidence (créée si le nom n'existe pas) :
    python -m scripts.onboard_residence "Résidences Nador" admin@email.com "Admin Full Name"

What it does:
    1. Trouve la résidence (par nom ou par ``--residence-id``) ou la crée
    2. Appelle Supabase Auth Admin API pour inviter l'admin (email avec lien
       de choix de mot de passe)
    3. Crée/met à jour la ligne ``users`` (staff_profiles) en ``admin``
       rattachée à la résidence — avec ``email`` et ``hashed_password``
       renseignés (colonne NOT NULL depuis la migration 0006 ; sans eux
       l'insertion échoue en IntegrityError sur une base neuve)

Prerequisites:
    - ``backend/.env`` doit avoir DATABASE_URL, SUPABASE_URL,
      et SUPABASE_SERVICE_ROLE_KEY valides
    - Le trigger ``schema.sql`` sur ``auth.users`` peut pré-créer une ligne
      ``users`` placeholder (role=staff, residence NULL) — ce script utilise
      ``merge()`` donc il fonctionne que le trigger ait tiré ou non.

Output:
    - Residence ID (UUID)
    - L'admin reçoit l'email d'invitation Supabase. Après avoir choisi son
      mot de passe et s'être connecté, il voit le dashboard complet.
"""

from __future__ import annotations

import argparse
import sys
import uuid

from sqlalchemy.orm import Session

# Ensure the backend/ package is on sys.path when run as -m scripts.onboard_residence
sys.path.insert(0, ".")

from app.core.config import settings  # noqa: E402
from app.core.supabase_client import get_supabase_admin  # noqa: E402
from app.db.session import SessionLocal  # noqa: E402
from app.models.residence import Residence  # noqa: E402
from app.models.staff_profile import StaffProfile, StaffRole  # noqa: E402


def onboard_residence(
    db: Session,
    residence_name: str,
    admin_email: str,
    admin_full_name: str,
    residence_id: str | None = None,
) -> dict:
    """Core onboarding logic — reusable from other scripts or tests.

    ``residence_id`` (optionnel) : rattache l'admin à CETTE résidence
    (erreur si elle n'existe pas). Sinon ``residence_name`` est cherché dans
    la base — une résidence existante est réutilisée (pas de doublon), une
    nouvelle n'est créée que si le nom est inconnu.
    """

    # ── 1. Find or create the residence ────────────────────────────────
    if residence_id:
        residence = db.query(Residence).filter(Residence.id == uuid.UUID(residence_id)).first()
        if not residence:
            raise ValueError(f"Residence {residence_id} not found")
        print(f"  ✅ Residence found:    {residence.name}  (id={residence.id})")
    else:
        residence = db.query(Residence).filter(Residence.name == residence_name).first()
        if residence is None:
            residence = Residence(name=residence_name, is_active=True)
            db.add(residence)
            db.flush()  # get residence.id without committing yet
            print(f"  ✅ Residence created:  {residence_name}  (id={residence.id})")
        else:
            print(f"  ✅ Residence found:    {residence_name}  (id={residence.id}) — reuse")
    residence_id = residence.id

    # ── 2. Invite the admin via Supabase Auth ──────────────────────
    # This sends an email; the user sets their password on first login.
    # The auth.users trigger (schema.sql) may fire here and create a
    # placeholder staff_profiles row — we handle that in step 3.
    supabase = get_supabase_admin()
    result = supabase.auth.admin.invite_user_by_email(
        admin_email,
        {"data": {"full_name": admin_full_name}},
    )
    new_user_id = uuid.UUID(result.user.id)
    print(f"  ✅ Invite sent to  {admin_email}  (user id={new_user_id})")

    # ── 3. Create/update staff_profiles as admin ──────────────
    # Use merge() instead of add() because the auth.users trigger may
    # have already inserted a placeholder row (role=staff,
    # residence_id=null). merge() acts as upsert — it inserts if the row
    # doesn't exist yet, or updates the existing one.
    # ``email`` et ``hashed_password`` sont NOT NULL depuis la migration
    # 0006 : ils doivent être renseignés à l'insertion (quand le trigger
    # n'a pas tiré), sans quoi IntegrityError sur une base neuve.
    profile = StaffProfile(
        id=new_user_id,
        residence_id=residence_id,
        email=admin_email,
        hashed_password="supabase-auth",
        full_name=admin_full_name,
        role=StaffRole.ADMIN,
        is_active=True,
    )
    db.merge(profile)
    db.commit()
    print(f"  ✅ Staff profile:  {admin_full_name}  (role=admin)")

    return {
        "residence_id": str(residence_id),
        "residence_name": residence.name,
        "admin_user_id": str(new_user_id),
        "admin_email": admin_email,
        "next_steps": [
            "1. The admin receives a Supabase invite email → sets password",
            "2. Logs in at the frontend URL → accesses the dashboard",
            "3. Configures residence in Settings (logo, contacts, etc.)",
            "4. Adds apartments in Rooms",
        ],
    }


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Onboard a residence host — reuses the residence by name/id or creates it, invites the admin, and links the admin profile in one step.",
    )
    parser.add_argument("residence_name", help="Residence name (reused if it exists, created if not)")
    parser.add_argument("admin_email", help="Admin email address")
    parser.add_argument("admin_full_name", help="Admin full name (e.g. 'Ahmed Benali')")
    parser.add_argument(
        "--residence-id",
        dest="residence_id",
        default=None,
        help="UUID of an existing residence to attach the admin to (overrides name lookup)",
    )
    args = parser.parse_args()

    print(f"\n🚀  Onboarding residence host:  {args.residence_name}")
    print(f"    Admin:                {args.admin_full_name}  <{args.admin_email}>\n")

    db = SessionLocal()
    try:
        result = onboard_residence(
            db,
            args.residence_name,
            args.admin_email,
            args.admin_full_name,
            residence_id=args.residence_id,
        )
        print(f"\n✅  Onboarding complete!")
        print(f"    Residence ID:   {result['residence_id']}")
        print(f"    Admin:          {result['admin_email']}")
        print(f"\n📋  Next steps for the residence admin:")
        for step in result["next_steps"]:
            print(f"    {step}")
    except Exception as e:
        db.rollback()
        print(f"\n❌  Onboarding failed: {e}", file=sys.stderr)
        sys.exit(1)
    finally:
        db.close()


if __name__ == "__main__":
    main()
