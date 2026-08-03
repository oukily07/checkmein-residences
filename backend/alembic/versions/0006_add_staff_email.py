"""Add `email` and `hashed_password` to users (staff_profiles).

The StaffProfile model declares both columns as NOT NULL, but the original
0001 migration created staff_profiles without them and no later migration
added them. SQLAlchemy `db.query(StaffProfile)` therefore SELECTs
`users.email` / `users.hashed_password` and fails against a Postgres schema
built purely from Alembic migrations (tests never caught this because the
test suite uses `create_all()` which builds the schema from the models).

We add the columns nullable first (so existing rows are preserved), backfill
a placeholder value, then tighten to NOT NULL.

Revision ID: 0006
Revises: 0005
Create Date: 2026-07-31
"""

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import UUID


revision = "0006"
down_revision = "0005"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("users", sa.Column("email", sa.String(255), nullable=True))
    op.add_column("users", sa.Column("hashed_password", sa.String(255), nullable=True))

    # Backfill placeholders for any pre-existing rows (normally empty — real
    # values are written by staff_service on invite / trigger on signup).
    op.execute("UPDATE users SET email = 'legacy@local', hashed_password = 'supabase-auth' WHERE email IS NULL")

    op.alter_column("users", "email", nullable=False)
    op.alter_column("users", "hashed_password", nullable=False)


def downgrade() -> None:
    op.drop_column("users", "hashed_password")
    op.drop_column("users", "email")
