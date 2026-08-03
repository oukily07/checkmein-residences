"""Add `stay_duration` (duration in days) to check_ins.

This optional field is used by the admin UI to:
- Prompt for stay duration when creating a new reservation
- Send checkout reminder emails one day before checkout
- Display duration in the dashboard

The field stores an integer (number of days). It can be pre-computed from
checkin_date / checkout_date if not explicitly provided, but having it as
an editable field in the UI simplifies the admin workflow.

Revision ID: 0008
Revises: 0007
Create Date: 2026-08-01
"""

from alembic import op
import sqlalchemy as sa


revision = "0008"
down_revision = "0007"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("check_ins", sa.Column("stay_duration", sa.Integer(), nullable=True))
    # Backfill stay_duration from the date difference where possible
    op.execute(
        "UPDATE check_ins SET stay_duration = checkout_date - checkin_date WHERE stay_duration IS NULL AND checkout_date IS NOT NULL AND checkin_date IS NOT NULL"
    )


def downgrade() -> None:
    op.drop_column("check_ins", "stay_duration")