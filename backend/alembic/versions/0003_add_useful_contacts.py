"""Add `useful_contacts` column to rooms for per-apartment contact info.

Revision ID: 0003
Revises: 0002
Create Date: 2026-07-29 23:45:00.000000

Migration notes:
- Adds `useful_contacts` TEXT column to the `rooms` table for storing
  free-text contact information (name/phone pairs for the building manager,
  cleaning staff, technical support, etc.).
"""

import sqlalchemy as sa
from alembic import op

revision = "0003"
down_revision = "0002"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column(
        "rooms",
        sa.Column("useful_contacts", sa.Text, nullable=True),
    )


def downgrade():
    op.drop_column("rooms", "useful_contacts")
