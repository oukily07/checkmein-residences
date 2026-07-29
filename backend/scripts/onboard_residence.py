#!/usr/bin/env python3
"""Onboard a new hotel client in one shot.

Usage (from the backend/ directory):

    python -m scripts.onboard_hotel "Hotel Name" admin@email.com "Admin Full Name"

What it does:
    1. Creates a row in the ``hotels`` table
    2. Calls Supabase Auth Admin API to invite the admin user (sends an
       email with a password-set link)
    3. Creates/updates the ``staff_profiles`` row as ``hotel_admin`` linked
       to the residence — the invited person has full access the moment they
       accept the invite.

Prerequisites:
    - ``backend/.env`` must have valid DATABASE_URL, SUPABASE_URL,
      and SUPABASE_SERVICE_ROLE_KEY
    - The ``schema.sql`` trigger on ``auth.users`` must exist (it
      auto-creates a placeholder staff_profiles row on signup — this
      script uses ``merge()`` so it works regardless of trigger timing)

Output:
    - Hotel ID (UUID) — needed if you ever need to reference it directly
    - The admin gets a Supabase Auth invite email. Once they accept and
      log in, they see the full dashboard and can start configuring.
"""

from __future__ import annotations

import argparse
import sys
import uuid

from sqlalchemy.orm import Session

# Ensure the backend/ package is on sys.path when run as -m scripts.onboard_hotel
sys.path.insert(0, ".")

from app.core.config import settings  # noqa: E402
from app.core.supabase_client import get_supabase_admin  # noqa: E402
from app.db.session import SessionLocal  # noqa: E402
from app.models.residence import Residence  # noqa: E402
from app.models.staff_profile import StaffProfile, StaffRole  # noqa: E402


def onboard_hotel(
    db: Session,
    residence_name: str,
    admin_email: str,
    admin_full_name: str,
) -> dict:
    """Core onboarding logic — reusable from other scripts or tests."""

    # ── 1. Create the residence ──────────────────────────────────────────
    hotel = Residence(name=residence_name, is_active=True)
    db.add(hotel)
    db.flush()  # get hotel.id without committing yet
    residence_id = hotel.id
    print(f"  ✅ Hotel created:  {residence_name}  (id={residence_id})")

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

    # ── 3. Create/update staff_profiles as hotel_admin ──────────────
    # Use merge() instead of add() because the auth.users trigger may
    # have already inserted a placeholder row (role=reception_staff,
    # residence_id=null). merge() acts as upsert — it inserts if the row
    # doesn't exist yet, or updates the existing one.
    profile = StaffProfile(
        id=new_user_id,
        residence_id=residence_id,
        full_name=admin_full_name,
        role=StaffRole.ADMIN,
        is_active=True,
    )
    db.merge(profile)
    db.commit()
    print(f"  ✅ Staff profile:  {admin_full_name}  (role=hotel_admin)")

    return {
        "residence_id": str(residence_id),
        "residence_name": residence_name,
        "admin_user_id": str(new_user_id),
        "admin_email": admin_email,
        "next_steps": [
            "1. The admin receives a Supabase invite email → sets password",
            "2. Logs in at the frontend URL → accesses the dashboard",
            "3. Configures hotel in Settings (wifi, meals, checkout, etc.)",
            "4. Adds rooms in Rooms → QR codes are auto-generated",
            "5. Prints QR codes from QR Codes page → places in rooms",
            "6. Invites reception staff from the Staff page",
        ],
    }


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Onboard a new hotel client — creates hotel, admin account, and staff profile in one step.",
    )
    parser.add_argument("residence_name", help="Hotel name (e.g. 'Riad Al Fassia')")
    parser.add_argument("admin_email", help="Admin email address")
    parser.add_argument("admin_full_name", help="Admin full name (e.g. 'Ahmed Benali')")
    args = parser.parse_args()

    print(f"\n🚀  Onboarding new hotel:  {args.residence_name}")
    print(f"    Admin:                {args.admin_full_name}  <{args.admin_email}>\n")

    db = SessionLocal()
    try:
        result = onboard_hotel(db, args.residence_name, args.admin_email, args.admin_full_name)
        print(f"\n✅  Onboarding complete!")
        print(f"    Hotel ID:   {result['hotel_id']}")
        print(f"    Admin:      {result['admin_email']}")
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
