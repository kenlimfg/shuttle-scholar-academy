"""Store explicit usual teaching coaches without changing any existing lesson assignments."""

import sqlalchemy as sa
from alembic import op

revision = "0012_usual_coaches"
down_revision = "0011_advance_notice"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "recurring_slot_coaches",
        sa.Column("business_id", sa.String(36), nullable=False),
        sa.Column("recurring_slot_id", sa.String(36), nullable=False),
        sa.Column("coach_id", sa.String(36), nullable=False),
        sa.PrimaryKeyConstraint("business_id", "recurring_slot_id", "coach_id"),
        sa.ForeignKeyConstraint(
            ["recurring_slot_id", "business_id"],
            ["recurring_slots.id", "recurring_slots.business_id"],
        ),
        sa.ForeignKeyConstraint(["coach_id", "business_id"], ["coaches.id", "coaches.business_id"]),
    )


def downgrade() -> None:
    op.drop_table("recurring_slot_coaches")
