"""Salamanca pivot — model changes for résidences meublées.

Changes:
1. Move per-appartment fields from Residence → Room (wifi, address, etc.)
2. Remove hotel-only fields from Residence (meal hours, pool, gym)
3. Add new CheckIn columns (access_code, dates, booking_ref, phone, link_token)
4. Add new CheckInStatus enum values (link_sent, link_failed, link_opened, cancelled)
5. Rename constraint uq_room_per_hotel → uq_room_per_residence
6. Rename constraint/index on message_threads (hotel → residence)
7. Rename table staff_profiles → users

Revision ID: c47c99f756c9
Revises: 27fefa96ca35
Create Date: 2026-07-29

"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import UUID

revision = "c47c99f756c9"
down_revision = "27fefa96ca35"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # ================================================================== #
    # 1. ROOMS — add Salamanca apartment fields                         #
    # ================================================================== #
    op.add_column("rooms", sa.Column("address", sa.String(500), nullable=True))
    op.add_column("rooms", sa.Column("google_maps_url", sa.String(1024), nullable=True))
    op.add_column("rooms", sa.Column("parking_info", sa.Text(), nullable=True))
    op.add_column("rooms", sa.Column("wifi_name", sa.String(255), nullable=True))
    op.add_column("rooms", sa.Column("wifi_password", sa.String(255), nullable=True))
    op.add_column("rooms", sa.Column("house_rules", sa.Text(), nullable=True))
    op.add_column("rooms", sa.Column("arrival_instructions", sa.Text(), nullable=True))
    op.add_column("rooms", sa.Column("residence_guide", sa.Text(), nullable=True))
    op.add_column("rooms", sa.Column("checkin_time", sa.String(50), nullable=True))
    op.add_column("rooms", sa.Column("checkout_time", sa.String(50), nullable=True))
    op.add_column("rooms", sa.Column("building_name", sa.String(100), nullable=True))
    op.add_column(
        "rooms",
        sa.Column("requires_identity_scan", sa.Boolean(), server_default=sa.text("true"), nullable=False),
    )
    op.add_column(
        "rooms",
        sa.Column("requires_signature", sa.Boolean(), server_default=sa.text("false"), nullable=False),
    )
    op.add_column(
        "rooms",
        sa.Column("access_code_reveal_mode", sa.String(20), server_default="immediate", nullable=False),
    )

    # Rename constraint uq_room_per_hotel → uq_room_per_residence
    op.drop_constraint("uq_room_per_hotel", "rooms", type_="unique")
    op.create_unique_constraint("uq_room_per_residence", "rooms", ["residence_id", "room_number"])

    # ================================================================== #
    # 2. RESIDENCES — drop hotel-only fields                             #
    # ================================================================== #
    op.drop_column("residences", "wifi_name")
    op.drop_column("residences", "wifi_password")
    op.drop_column("residences", "breakfast_hours")
    op.drop_column("residences", "lunch_hours")
    op.drop_column("residences", "dinner_hours")
    op.drop_column("residences", "pool_hours")
    op.drop_column("residences", "gym_hours")
    op.drop_column("residences", "checkout_time")

    # ================================================================== #
    # 3. CHECK_INS — add reservation/booking fields                      #
    # ================================================================== #
    op.add_column(
        "check_ins",
        sa.Column("access_code", sa.String(50), nullable=False, server_default="0000"),
    )
    op.add_column("check_ins", sa.Column("checkin_date", sa.Date(), nullable=True))
    op.add_column("check_ins", sa.Column("checkout_date", sa.Date(), nullable=True))
    op.add_column("check_ins", sa.Column("booking_reference", sa.String(100), nullable=True))

    # guest_phone/email denormalized for sending the link
    op.add_column("check_ins", sa.Column("guest_phone", sa.String(50), nullable=True))
    op.add_column("check_ins", sa.Column("guest_email", sa.String(255), nullable=True))

    # link_token replaces QR code in the new flow
    op.add_column("check_ins", sa.Column("link_token", sa.String(100), nullable=True, unique=True))

    op.add_column("check_ins", sa.Column("sent_at", sa.DateTime(timezone=True), nullable=True))
    op.add_column("check_ins", sa.Column("delivery_status", sa.String(50), nullable=True))

    # created_by_staff_id references users.id (formerly staff_profiles)
    # NOTE: FK must reference "staff_profiles" here — the rename to "users"
    # happens later in this same migration (PostgreSQL auto-updates the FK).
    op.add_column(
        "check_ins",
        sa.Column("created_by_staff_id", UUID(as_uuid=True), nullable=True),
    )
    op.create_foreign_key(
        "fk_check_ins_created_by_staff",
        "check_ins", "staff_profiles",
        ["created_by_staff_id"], ["id"],
        ondelete="SET NULL",
    )

    # ================================================================== #
    # 4. CHECKIN STATUS enum — new values for the booking flow           #
    # ================================================================== #
    op.execute("ALTER TYPE checkinstatus ADD VALUE IF NOT EXISTS 'link_sent'")
    op.execute("ALTER TYPE checkinstatus ADD VALUE IF NOT EXISTS 'link_failed'")
    op.execute("ALTER TYPE checkinstatus ADD VALUE IF NOT EXISTS 'link_opened'")
    op.execute("ALTER TYPE checkinstatus ADD VALUE IF NOT EXISTS 'cancelled'")

    # ================================================================== #
    # 5. MESSAGE THREADS — rename constraint & index (hotel → residence) #
    # ================================================================== #
    op.drop_constraint("uq_thread_hotel_guest_channel", "message_threads", type_="unique")
    op.create_unique_constraint(
        "uq_thread_residence_guest_channel",
        "message_threads",
        ["residence_id", "guest_id", "channel", "external_contact_id"],
    )
    op.drop_index("ix_thread_hotel_status_updated", table_name="message_threads")
    op.create_index(
        "ix_thread_residence_status_updated",
        "message_threads",
        ["residence_id", "status", "updated_at"],
    )

    # ================================================================== #
    # 6. STAFF_PROFILES → USERS (model rename)                          #
    # ================================================================== #
    op.rename_table("staff_profiles", "users")

    # All existing FK references to staff_profiles are auto-updated
    # by PostgreSQL during table rename, so no ALTER needed here.


def downgrade() -> None:
    """Reverse the migration. Since this changes schema meaningfully on a
    fresh deployment, downgrade is provided for development rollbacks.
    In production, you would restore from backup rather than downgrade."""

    # ── Reverse 6: users → staff_profiles ──
    op.rename_table("users", "staff_profiles")

    # ── Reverse 5: message_threads constraint/index ──
    op.drop_index("ix_thread_residence_status_updated", table_name="message_threads")
    op.create_index("ix_thread_hotel_status_updated", "message_threads", ["residence_id", "status", "updated_at"])
    op.drop_constraint("uq_thread_residence_guest_channel", "message_threads", type_="unique")
    op.create_unique_constraint(
        "uq_thread_hotel_guest_channel",
        "message_threads",
        ["residence_id", "guest_id", "channel", "external_contact_id"],
    )

    # ── Reverse 4: checkinstatus — cannot remove enum values in PG ──
    # 'link_sent', 'link_failed', 'link_opened', 'cancelled' remain in
    # the type but will not be used if this downgrade is rolled back.
    # A full removal would need a new type, which is not worth it here.

    # ── Reverse 3: check_ins ──
    op.drop_constraint("fk_check_ins_created_by_staff", "check_ins", type_="foreignkey")
    op.drop_column("check_ins", "created_by_staff_id")
    op.drop_column("check_ins", "delivery_status")
    op.drop_column("check_ins", "sent_at")
    op.drop_column("check_ins", "link_token")
    op.drop_column("check_ins", "guest_email")
    op.drop_column("check_ins", "guest_phone")
    op.drop_column("check_ins", "booking_reference")
    op.drop_column("check_ins", "checkout_date")
    op.drop_column("check_ins", "checkin_date")
    op.drop_column("check_ins", "access_code")

    # ── Reverse 2: residences ──
    op.add_column("residences", sa.Column("checkout_time", sa.String(50), nullable=True))
    op.add_column("residences", sa.Column("gym_hours", sa.String(100), nullable=True))
    op.add_column("residences", sa.Column("pool_hours", sa.String(100), nullable=True))
    op.add_column("residences", sa.Column("dinner_hours", sa.String(100), nullable=True))
    op.add_column("residences", sa.Column("lunch_hours", sa.String(100), nullable=True))
    op.add_column("residences", sa.Column("breakfast_hours", sa.String(100), nullable=True))
    op.add_column("residences", sa.Column("wifi_password", sa.String(255), nullable=True))
    op.add_column("residences", sa.Column("wifi_name", sa.String(255), nullable=True))

    # ── Reverse 1: rooms ──
    op.drop_constraint("uq_room_per_residence", "rooms", type_="unique")
    op.create_unique_constraint("uq_room_per_hotel", "rooms", ["residence_id", "room_number"])

    op.drop_column("rooms", "access_code_reveal_mode")
    op.drop_column("rooms", "requires_signature")
    op.drop_column("rooms", "requires_identity_scan")
    op.drop_column("rooms", "building_name")
    op.drop_column("rooms", "checkout_time")
    op.drop_column("rooms", "checkin_time")
    op.drop_column("rooms", "residence_guide")
    op.drop_column("rooms", "arrival_instructions")
    op.drop_column("rooms", "house_rules")
    op.drop_column("rooms", "wifi_password")
    op.drop_column("rooms", "wifi_name")
    op.drop_column("rooms", "parking_info")
    op.drop_column("rooms", "google_maps_url")
    op.drop_column("rooms", "address")
