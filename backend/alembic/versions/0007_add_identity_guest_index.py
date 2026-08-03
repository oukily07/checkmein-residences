"""Add `identity_documents.guest_index` (latent model/DB drift).

`IdentityDocument.guest_index` (INTEGER NOT NULL, default 0) is declared in
the model and used throughout the identity-verification flow, but no
migration ever created the column. The production schema (built purely from
Alembic) therefore lacks it and every reservation-detail query that touches
identity documents 500s with `column identity_documents.guest_index does not
exist`. The test suite missed this because it builds the schema with
`create_all()` from the models.

Revision ID: 0007
Revises: 0006
Create Date: 2026-07-31
"""

from alembic import op
import sqlalchemy as sa


revision = "0007"
down_revision = "0006"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # Add nullable first so existing rows are preserved, backfill the Python
    # default (0), then tighten to NOT NULL to match the model.
    op.add_column(
        "identity_documents",
        sa.Column("guest_index", sa.Integer(), nullable=True),
    )
    op.execute("UPDATE identity_documents SET guest_index = 0 WHERE guest_index IS NULL")
    op.alter_column("identity_documents", "guest_index", nullable=False)


def downgrade() -> None:
    op.drop_column("identity_documents", "guest_index")
