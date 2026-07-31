"""Add `language` column to check_ins for localized guest emails.

Revision ID: 0004
Revises: 0003
Create Date: 2026-07-31 00:00:00.000000

Migration notes:
- Adds a `language` VARCHAR(10) column to the `check_ins` table. Captured
  when the guest opens their booking link (`?lang=` on resolve_booking_link)
  and used to send the reminder/confirmation emails in the guest's language
  (fr/en/es/de/ar). NULL → emails fall back to French.
"""

import sqlalchemy as sa
from alembic import op

revision = "0004"
down_revision = "0003"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column(
        "check_ins",
        sa.Column("language", sa.String(10), nullable=True),
    )


def downgrade():
    op.drop_column("check_ins", "language")
