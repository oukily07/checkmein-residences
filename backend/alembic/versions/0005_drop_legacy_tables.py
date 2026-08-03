"""Drop orphaned legacy tables (qr_codes, audit_logs, reminder_logs).

Revision ID: 0005
Revises: 0004
Create Date: 2026-07-31 00:00:00.000000

Migration notes:
- These three tables were created in 0001 by the legacy hotel product but
  have NO corresponding SQLAlchemy model anymore (dead code, never written
  to since the Salamanca pivot). See app/db/base_all.py comments.
- qr_codes: replaced by link_token (secure URL sent by email, no QR codes).
- audit_logs: model removed, never written to.
- reminder_logs: reminder scheduler removed; the checkout reminder is sent
  by guest_flow/booking flows, not a per-day log.
- Also drops the orphaned `remindertype` ENUM type created for reminder_logs.
"""

import sqlalchemy as sa
from alembic import op

revision = "0005"
down_revision = "0004"
branch_labels = None
depends_on = None


def upgrade():
    # Leaf tables — nothing references them, drop in any order.
    op.drop_table("reminder_logs")
    op.drop_table("audit_logs")
    op.drop_table("qr_codes")
    # ENUM type created by reminder_logs' `reminder_type` column — now orphaned.
    op.execute("DROP TYPE IF EXISTS remindertype")


def downgrade():
    # Recreate the three tables with their original 0001 shapes.
    op.execute("CREATE TYPE remindertype AS ENUM ('breakfast', 'lunch', 'dinner', 'checkout')")

    op.create_table(
        "qr_codes",
        sa.Column("id", sa.UUID(), primary_key=True),
        sa.Column("residence_id", sa.UUID(), sa.ForeignKey("residences.id", ondelete="CASCADE"), nullable=False),
        sa.Column("room_id", sa.UUID(), sa.ForeignKey("rooms.id", ondelete="CASCADE"), nullable=False),
        sa.Column("code", sa.String(16), nullable=False, unique=True),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.text("true")),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )

    op.create_table(
        "audit_logs",
        sa.Column("id", sa.UUID(), primary_key=True),
        sa.Column("residence_id", sa.UUID(), sa.ForeignKey("residences.id", ondelete="CASCADE"), nullable=False),
        sa.Column("actor_user_id", sa.UUID(), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("action", sa.String(255), nullable=False),
        sa.Column("entity_type", sa.String(100), nullable=False),
        sa.Column("entity_id", sa.String(100), nullable=False),
        sa.Column("meta", sa.JSON(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )

    op.create_table(
        "reminder_logs",
        sa.Column("id", sa.UUID(), primary_key=True),
        sa.Column("residence_id", sa.UUID(), sa.ForeignKey("residences.id", ondelete="CASCADE"), nullable=False),
        sa.Column("check_in_id", sa.UUID(), sa.ForeignKey("check_ins.id", ondelete="CASCADE"), nullable=False),
        sa.Column(
            "reminder_type",
            sa.Enum("breakfast", "lunch", "dinner", "checkout", name="remindertype", create_type=False),
            nullable=False,
        ),
        sa.Column("reminder_date", sa.String(), nullable=False),
        sa.Column("provider_message_id", sa.String(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )
