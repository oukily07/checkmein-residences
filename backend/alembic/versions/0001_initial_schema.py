"""Initial schema — all application tables, enums, and constraints.

Generated from SQLAlchemy models in app/models/*.py. This is the ONE
migration that creates everything; subsequent migrations only diff against
this baseline.

Enums are created as native PostgreSQL enums matching the SQLAlchemy
Enum types. FK constraints, unique constraints, and composite indexes
are included here per model definitions.

Revision ID: 0001
Revises: None
Create Date: 2026-07-26

"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import UUID, JSONB

revision = "0001"
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    # ------------------------------------------------------------------ #
    # Extensions                                                         #
    # ------------------------------------------------------------------ #
    op.execute('CREATE EXTENSION IF NOT EXISTS "uuid-ossp"')

    # ------------------------------------------------------------------ #
    # Enums                                                              #
    # ------------------------------------------------------------------ #
    op.execute("CREATE TYPE staffrole AS ENUM ('super_admin', 'admin', 'staff')")
    op.execute("CREATE TYPE checkinstatus AS ENUM ('pending', 'identity_verified', 'signed', 'completed', 'expired')")
    op.execute("CREATE TYPE documenttype AS ENUM ('passport', 'national_id')")
    op.execute("CREATE TYPE threadchannel AS ENUM ('whatsapp', 'sms', 'email')")
    op.execute("CREATE TYPE threadstatus AS ENUM ('open', 'closed', 'blocked')")
    op.execute("CREATE TYPE messagedirection AS ENUM ('inbound', 'outbound')")
    op.execute("CREATE TYPE messagestatus AS ENUM ('pending', 'sent', 'delivered', 'read', 'failed')")
    op.execute("CREATE TYPE messagetype AS ENUM ('text', 'image', 'video', 'document', 'audio', 'location', 'contact', 'template', 'interactive')")
    op.execute("CREATE TYPE remindertype AS ENUM ('breakfast', 'lunch', 'dinner', 'checkout', 'gym')")

    # ------------------------------------------------------------------ #
    # hotels                                                             #
    # ------------------------------------------------------------------ #
    op.create_table(
        "residences",
        sa.Column("id", UUID(as_uuid=True), primary_key=True, server_default=sa.text("uuid_generate_v4()")),
        sa.Column("name", sa.String(255), nullable=False),
        sa.Column("logo_url", sa.String(1024), nullable=True),
        sa.Column("welcome_message", sa.String(1024), nullable=True),
        sa.Column("wifi_name", sa.String(255), nullable=True),
        sa.Column("wifi_password", sa.String(255), nullable=True),
        sa.Column("breakfast_hours", sa.String(100), nullable=True),
        sa.Column("lunch_hours", sa.String(100), nullable=True),
        sa.Column("dinner_hours", sa.String(100), nullable=True),
        sa.Column("pool_hours", sa.String(100), nullable=True),
        sa.Column("gym_hours", sa.String(100), nullable=True),
        sa.Column("checkout_time", sa.String(50), nullable=True),
        sa.Column("reception_phone", sa.String(50), nullable=True),
        sa.Column("whatsapp_number", sa.String(50), nullable=True),
        sa.Column("emergency_contact", sa.String(50), nullable=True),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.text("true")),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )

    # ------------------------------------------------------------------ #
    # staff_profiles                                                     #
    # Note: id is NOT auto-generated — it mirrors auth.users.id          #
    # ------------------------------------------------------------------ #
    op.create_table(
        "staff_profiles",
        sa.Column("id", UUID(as_uuid=True), primary_key=True),
        sa.Column("residence_id", UUID(as_uuid=True), sa.ForeignKey("residences.id", ondelete="SET NULL"), nullable=True, index=True),
        sa.Column("full_name", sa.String(255), nullable=False),
        sa.Column("role", sa.Enum("super_admin", "admin", "staff", name="staffrole"), nullable=False),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.text("true")),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )

    # ------------------------------------------------------------------ #
    # rooms                                                              #
    # ------------------------------------------------------------------ #
    op.create_table(
        "rooms",
        sa.Column("id", UUID(as_uuid=True), primary_key=True, server_default=sa.text("uuid_generate_v4()")),
        sa.Column("residence_id", UUID(as_uuid=True), sa.ForeignKey("residences.id", ondelete="CASCADE"), nullable=False, index=True),
        sa.Column("room_number", sa.String(50), nullable=False),
        sa.Column("floor", sa.String(50), nullable=True),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.text("true")),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.UniqueConstraint("residence_id", "room_number", name="uq_room_per_hotel"),
    )

    # ------------------------------------------------------------------ #
    # guests                                                             #
    # ------------------------------------------------------------------ #
    op.create_table(
        "guests",
        sa.Column("id", UUID(as_uuid=True), primary_key=True, server_default=sa.text("uuid_generate_v4()")),
        sa.Column("residence_id", UUID(as_uuid=True), sa.ForeignKey("residences.id", ondelete="CASCADE"), nullable=False, index=True),
        sa.Column("first_name", sa.String(255), nullable=True),
        sa.Column("last_name", sa.String(255), nullable=True),
        sa.Column("email", sa.String(255), nullable=True),
        sa.Column("phone", sa.String(50), nullable=True),
        sa.Column("date_of_birth", sa.String(20), nullable=True),
        sa.Column("nationality", sa.String(100), nullable=True),
        sa.Column("gender", sa.String(20), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )

    # ------------------------------------------------------------------ #
    # qr_codes                                                           #
    # ------------------------------------------------------------------ #
    op.create_table(
        "qr_codes",
        sa.Column("id", UUID(as_uuid=True), primary_key=True, server_default=sa.text("uuid_generate_v4()")),
        sa.Column("residence_id", UUID(as_uuid=True), sa.ForeignKey("residences.id", ondelete="CASCADE"), nullable=False, index=True),
        sa.Column("room_id", UUID(as_uuid=True), sa.ForeignKey("rooms.id", ondelete="CASCADE"), nullable=False, index=True),
        sa.Column("code", sa.String(16), nullable=False, unique=True, index=True),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.text("true")),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )

    # ------------------------------------------------------------------ #
    # check_ins                                                          #
    # ------------------------------------------------------------------ #
    op.create_table(
        "check_ins",
        sa.Column("id", UUID(as_uuid=True), primary_key=True, server_default=sa.text("uuid_generate_v4()")),
        sa.Column("residence_id", UUID(as_uuid=True), sa.ForeignKey("residences.id", ondelete="CASCADE"), nullable=False, index=True),
        sa.Column("room_id", UUID(as_uuid=True), sa.ForeignKey("rooms.id", ondelete="CASCADE"), nullable=False, index=True),
        sa.Column("guest_id", UUID(as_uuid=True), sa.ForeignKey("guests.id", ondelete="CASCADE"), nullable=False, index=True),
        sa.Column("number_of_guests", sa.Integer(), nullable=False, server_default=sa.text("1")),
        sa.Column("status", sa.Enum("pending", "identity_verified", "signed", "completed", "expired", name="checkinstatus"), nullable=False, server_default=sa.text("'pending'")),
        sa.Column("arrival_time", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )

    # ------------------------------------------------------------------ #
    # identity_documents                                                 #
    # ------------------------------------------------------------------ #
    op.create_table(
        "identity_documents",
        sa.Column("id", UUID(as_uuid=True), primary_key=True, server_default=sa.text("uuid_generate_v4()")),
        sa.Column("residence_id", UUID(as_uuid=True), sa.ForeignKey("residences.id", ondelete="CASCADE"), nullable=False, index=True),
        sa.Column("check_in_id", UUID(as_uuid=True), sa.ForeignKey("check_ins.id", ondelete="CASCADE"), nullable=False, index=True),
        sa.Column("document_type", sa.Enum("passport", "national_id", name="documenttype"), nullable=False),
        sa.Column("image_path", sa.String(1024), nullable=False),
        sa.Column("document_number", sa.String(100), nullable=True),
        sa.Column("expiration_date", sa.String(20), nullable=True),
        sa.Column("raw_ocr_text", sa.Text(), nullable=True),
        sa.Column("parsed_fields", JSONB(), nullable=True),
        sa.Column("is_confirmed_by_guest", sa.Boolean(), nullable=False, server_default=sa.text("false")),
        sa.Column("mismatch_fields", JSONB(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )

    # ------------------------------------------------------------------ #
    # signatures                                                         #
    # ------------------------------------------------------------------ #
    op.create_table(
        "signatures",
        sa.Column("id", UUID(as_uuid=True), primary_key=True, server_default=sa.text("uuid_generate_v4()")),
        sa.Column("residence_id", UUID(as_uuid=True), sa.ForeignKey("residences.id", ondelete="CASCADE"), nullable=False, index=True),
        sa.Column("check_in_id", UUID(as_uuid=True), sa.ForeignKey("check_ins.id", ondelete="CASCADE"), nullable=False, index=True),
        sa.Column("image_path", sa.String(1024), nullable=False),
        sa.Column("accepted_terms", sa.Boolean(), nullable=False, server_default=sa.text("false")),
        sa.Column("accepted_privacy_policy", sa.Boolean(), nullable=False, server_default=sa.text("false")),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )

    # ------------------------------------------------------------------ #
    # audit_logs                                                         #
    # ------------------------------------------------------------------ #
    op.create_table(
        "audit_logs",
        sa.Column("id", UUID(as_uuid=True), primary_key=True, server_default=sa.text("uuid_generate_v4()")),
        sa.Column("residence_id", UUID(as_uuid=True), sa.ForeignKey("residences.id", ondelete="CASCADE"), nullable=False, index=True),
        sa.Column("actor_user_id", UUID(as_uuid=True), sa.ForeignKey("staff_profiles.id", ondelete="SET NULL"), nullable=True),
        sa.Column("action", sa.String(255), nullable=False),
        sa.Column("entity_type", sa.String(100), nullable=False),
        sa.Column("entity_id", sa.String(100), nullable=False),
        sa.Column("meta", JSONB(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )

    # ------------------------------------------------------------------ #
    # message_threads                                                    #
    # ------------------------------------------------------------------ #
    op.create_table(
        "message_threads",
        sa.Column("id", UUID(as_uuid=True), primary_key=True, server_default=sa.text("uuid_generate_v4()")),
        sa.Column("residence_id", UUID(as_uuid=True), sa.ForeignKey("residences.id", ondelete="CASCADE"), nullable=False, index=True),
        sa.Column("guest_id", UUID(as_uuid=True), sa.ForeignKey("guests.id", ondelete="CASCADE"), nullable=False, index=True),
        sa.Column("channel", sa.Enum("whatsapp", "sms", "email", name="threadchannel"), nullable=False),
        sa.Column("external_contact_id", sa.String(50), nullable=False, index=True),
        sa.Column("status", sa.Enum("open", "closed", "blocked", name="threadstatus"), nullable=False, server_default=sa.text("'open'")),
        sa.Column("last_message_preview", sa.Text(), nullable=True),
        sa.Column("last_message_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("unread_count", sa.Integer(), nullable=False, server_default=sa.text("0")),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.UniqueConstraint("residence_id", "guest_id", "channel", "external_contact_id", name="uq_thread_hotel_guest_channel"),
    )
    op.create_index("ix_thread_hotel_status_updated", "message_threads", ["residence_id", "status", "updated_at"])

    # ------------------------------------------------------------------ #
    # messages                                                           #
    # ------------------------------------------------------------------ #
    op.create_table(
        "messages",
        sa.Column("id", UUID(as_uuid=True), primary_key=True, server_default=sa.text("uuid_generate_v4()")),
        sa.Column("thread_id", UUID(as_uuid=True), sa.ForeignKey("message_threads.id", ondelete="CASCADE"), nullable=False, index=True),
        sa.Column("direction", sa.Enum("inbound", "outbound", name="messagedirection"), nullable=False),
        sa.Column("type", sa.Enum("text", "image", "video", "document", "audio", "location", "contact", "template", "interactive", name="messagetype"), nullable=False),
        sa.Column("status", sa.Enum("pending", "sent", "delivered", "read", "failed", name="messagestatus"), nullable=False, server_default=sa.text("'pending'")),
        sa.Column("content_text", sa.Text(), nullable=True),
        sa.Column("content_media_url", sa.String(2048), nullable=True),
        sa.Column("content_media_type", sa.String(100), nullable=True),
        sa.Column("content_media_size", sa.Integer(), nullable=True),
        sa.Column("template_name", sa.String(255), nullable=True),
        sa.Column("template_language", sa.String(10), nullable=True),
        sa.Column("template_parameters", JSONB(), nullable=True),
        sa.Column("provider_message_id", sa.String(255), nullable=True, unique=True, index=True),
        sa.Column("provider_received_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("error_code", sa.String(100), nullable=True),
        sa.Column("error_message", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )
    op.create_index("ix_message_thread_created", "messages", ["thread_id", "created_at"])
    op.create_index("ix_message_provider_id", "messages", ["provider_message_id"])

    # ------------------------------------------------------------------ #
    # reminder_logs                                                      #
    # ------------------------------------------------------------------ #
    op.create_table(
        "reminder_logs",
        sa.Column("id", UUID(as_uuid=True), primary_key=True, server_default=sa.text("uuid_generate_v4()")),
        sa.Column("residence_id", UUID(as_uuid=True), sa.ForeignKey("residences.id", ondelete="CASCADE"), nullable=False, index=True),
        sa.Column("check_in_id", UUID(as_uuid=True), sa.ForeignKey("check_ins.id", ondelete="CASCADE"), nullable=False, index=True),
        sa.Column("reminder_type", sa.Enum("breakfast", "lunch", "dinner", "checkout", name="remindertype"), nullable=False),
        sa.Column("reminder_date", sa.String(), nullable=False),
        sa.Column("provider_message_id", sa.String(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )


def downgrade() -> None:
    """Drops everything in reverse dependency order — FK children first,
    then parent tables, then enums."""
    op.drop_table("reminder_logs")
    op.drop_table("messages")
    op.drop_table("message_threads")
    op.drop_table("audit_logs")
    op.drop_table("signatures")
    op.drop_table("identity_documents")
    op.drop_table("check_ins")
    op.drop_table("qr_codes")
    op.drop_table("guests")
    op.drop_table("rooms")
    op.drop_table("staff_profiles")
    op.drop_table("residences")

    op.execute("DROP TYPE IF EXISTS remindertype")
    op.execute("DROP TYPE IF EXISTS messagestatus")
    op.execute("DROP TYPE IF EXISTS messagetype")
    op.execute("DROP TYPE IF EXISTS messagedirection")
    op.execute("DROP TYPE IF EXISTS threadstatus")
    op.execute("DROP TYPE IF EXISTS threadchannel")
    op.execute("DROP TYPE IF EXISTS documenttype")
    op.execute("DROP TYPE IF EXISTS checkinstatus")
    op.execute("DROP TYPE IF EXISTS staffrole")
