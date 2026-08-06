"""Add composite indexes on check_ins for the dashboard list hot path.

The host dashboard lists reservations with:
    WHERE residence_id = :rid [AND status = :s] ORDER BY created_at DESC

The existing single-column index on residence_id lets Postgres find the
rows but forces a sort on created_at afterwards. A composite index makes
the sort (and the status filter) index-driven:

    - ix_check_ins_residence_created_at (residence_id, created_at DESC)
      → the default list (ORDER BY created_at DESC) scans the index in
        order, no filesort.
    - ix_check_ins_residence_status (residence_id, status)
      → the ?status= filter walks a small per-residence status slice.

Revision ID: 0009
Revises: 0008
Create Date: 2026-08-06
"""

from alembic import op

revision = "0009"
down_revision = "0008"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_index(
        "ix_check_ins_residence_created_at",
        "check_ins",
        ["residence_id", "created_at"],
        postgresql_ops={"created_at": "DESC"},
    )
    op.create_index(
        "ix_check_ins_residence_status",
        "check_ins",
        ["residence_id", "status"],
    )


def downgrade() -> None:
    op.drop_index("ix_check_ins_residence_status", table_name="check_ins")
    op.drop_index("ix_check_ins_residence_created_at", table_name="check_ins")
