"""Retain whole-lesson changes and suppress charges for unbilled cancelled places."""

import sqlalchemy as sa
from alembic import op

revision = "0014_lesson_changes"
down_revision = "0013_plan_revisions"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "lesson_participants",
        sa.Column(
            "cancelled_before_billing", sa.Boolean(), nullable=False, server_default=sa.false()
        ),
    )
    op.create_table(
        "lesson_changes",
        sa.Column("lesson_id", sa.String(64), nullable=False),
        sa.Column("business_id", sa.String(36), nullable=False),
        sa.Column("replacement_id", sa.String(64)),
        sa.Column("actor_id", sa.String(36), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("local_date", sa.Date(), nullable=False),
        sa.Column("request_hash", sa.String(64), nullable=False),
        sa.Column("outcomes", sa.JSON(), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.PrimaryKeyConstraint("lesson_id", "business_id"),
        sa.ForeignKeyConstraint(
            ["lesson_id", "business_id"], ["lessons.id", "lessons.business_id"]
        ),
        sa.ForeignKeyConstraint(
            ["replacement_id", "business_id"], ["lessons.id", "lessons.business_id"]
        ),
    )


def downgrade() -> None:
    raise RuntimeError("Restore a pre-upgrade backup to retain the original lesson history.")
