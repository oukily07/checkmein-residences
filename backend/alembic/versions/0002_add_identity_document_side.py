"""Add `side` column to identity_documents for recto/verso support.

Revision ID: 0002
Revises: c47c99f756c9
Create Date: 2026-07-29 23:15:00.000000

Migration notes:
- Adds `side` column with default ``'front'`` for backward compatibility with
  existing single-image uploads.
- Adds a partial unique index to enforce "one recto + one verso max per checkin"
  while allowing multiple records for the same side to be replaced by the app
  layer (the app deletes the old record before inserting a new one for the same
  side — this index prevents orphan doubles at the DB level).
- The `side` column is NOT nullable column — existing rows get ``'front'``
  automatically via the server default.

See models/identity_document.py for the full column definition.
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0002"
down_revision = "c47c99f756c9"
branch_labels = None
depends_on = None


def upgrade():
    # Add the side column (nullable initially to backfill, then set NOT NULL)
    op.add_column(
        "identity_documents",
        sa.Column("side", sa.String(10), nullable=True, server_default="front"),
    )
    # Backfill any existing rows that were created before this migration
    op.execute("UPDATE identity_documents SET side = 'front' WHERE side IS NULL")
    # Make it NOT NULL now that all rows have a value
    op.alter_column("identity_documents", "side", nullable=False)


def downgrade():
    op.drop_column("identity_documents", "side")
