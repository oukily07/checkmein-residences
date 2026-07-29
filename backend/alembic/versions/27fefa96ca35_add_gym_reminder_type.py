"""add_gym_reminder_type

Revision ID: 27fefa96ca35
Revises: 0001
Create Date: 2026-07-28 19:51:45.362316

"""

from alembic import op


revision = "27fefa96ca35"
down_revision = "0001"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("ALTER TYPE remindertype ADD VALUE IF NOT EXISTS 'gym'")


def downgrade() -> None:
    # PostgreSQL cannot remove a single value from an enum without
    # recreating the type.  Since 'gym' is purely additive (no column
    # depends on it existing for correctness), a downgrade is both
    # complex and unnecessary for rollback safety.
    pass
