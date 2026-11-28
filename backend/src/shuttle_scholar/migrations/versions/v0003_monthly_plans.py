"""Keep monthly drafts and their stable lesson/participant snapshots."""

import sqlalchemy as sa
from alembic import op

revision = "0003_monthly_plans"
down_revision = "0002_students_and_resources"
branch_labels: tuple[str, ...] | None = None
depends_on: str | None = None


def upgrade() -> None:
    op.create_table(
        "monthly_plans",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("business_id", sa.String(36), sa.ForeignKey("businesses.id"), primary_key=True),
        sa.Column("month", sa.String(7), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("status", sa.String(12), nullable=False),
        sa.Column("business_timezone", sa.String(64), nullable=False),
        sa.Column("currency", sa.String(3), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
        sa.UniqueConstraint("business_id", "month", name="monthly_plan_business_month"),
        sa.CheckConstraint("status IN ('draft', 'confirmed')", name="monthly_plan_status"),
        sa.CheckConstraint("version > 0", name="monthly_plan_version"),
    )
    with op.batch_alter_table("lessons", recreate="always") as batch:
        batch.alter_column("venue_name", existing_type=sa.String(120), nullable=True)
        batch.add_column(sa.Column("monthly_plan_id", sa.String(36)))
        batch.add_column(sa.Column("recurring_slot_id", sa.String(36)))
        batch.add_column(sa.Column("local_date", sa.Date()))
        batch.add_column(sa.Column("class_type_name", sa.String(120)))
        batch.add_column(sa.Column("fee_amount_minor", sa.BigInteger()))
        batch.add_column(sa.Column("fee_unit", sa.String(10)))
        batch.add_column(sa.Column("fee_scope", sa.String(10)))
        batch.add_column(sa.Column("players_per_court", sa.BigInteger()))
        batch.add_column(sa.Column("players_per_coach", sa.BigInteger()))
        batch.add_column(
            sa.Column("source_active", sa.Boolean(), nullable=False, server_default="1")
        )
        batch.add_column(sa.Column("is_closed", sa.Boolean(), nullable=False, server_default="0"))
        batch.create_foreign_key(
            "lesson_monthly_plan",
            "monthly_plans",
            ["monthly_plan_id", "business_id"],
            ["id", "business_id"],
        )
        batch.create_foreign_key(
            "lesson_recurring_slot",
            "recurring_slots",
            ["recurring_slot_id", "business_id"],
            ["id", "business_id"],
        )
        batch.create_unique_constraint(
            "lesson_source_date", ["business_id", "recurring_slot_id", "local_date"]
        )
        batch.create_check_constraint(
            "lesson_plan_snapshot",
            "monthly_plan_id IS NULL OR (recurring_slot_id IS NOT NULL AND local_date IS NOT NULL "
            "AND class_type_name IS NOT NULL AND fee_unit IS NOT NULL AND fee_scope IS NOT NULL)",
        )
    op.create_table(
        "lesson_participants",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("business_id", sa.String(36), sa.ForeignKey("businesses.id"), primary_key=True),
        sa.Column("lesson_id", sa.String(64), nullable=False),
        sa.Column("student_id", sa.String(36), nullable=False),
        sa.Column("student_name", sa.String(120), nullable=False),
        sa.Column("billing_frequency", sa.String(20), nullable=False),
        sa.Column("source_active", sa.Boolean(), nullable=False),
        sa.Column("included", sa.Boolean(), nullable=False),
        sa.ForeignKeyConstraint(
            ["lesson_id", "business_id"],
            ["lessons.id", "lessons.business_id"],
            name="participant_lesson",
        ),
        sa.ForeignKeyConstraint(
            ["student_id", "business_id"],
            ["students.id", "students.business_id"],
            name="participant_student",
        ),
        sa.UniqueConstraint(
            "business_id", "lesson_id", "student_id", name="participant_lesson_student"
        ),
        sa.CheckConstraint(
            "billing_frequency IN ('monthly', 'after_lesson')", name="participant_billing"
        ),
    )


def downgrade() -> None:
    if op.get_bind().scalar(sa.text("SELECT COUNT(*) FROM monthly_plans")):
        raise RuntimeError(
            "Monthly plans exist. Restore a pre-upgrade backup instead of discarding them."
        )
    op.drop_table("lesson_participants")
    with op.batch_alter_table("lessons", recreate="always") as batch:
        batch.drop_constraint("lesson_plan_snapshot", type_="check")
        batch.drop_constraint("lesson_source_date", type_="unique")
        batch.drop_constraint("lesson_recurring_slot", type_="foreignkey")
        batch.drop_constraint("lesson_monthly_plan", type_="foreignkey")
        for column in (
            "monthly_plan_id",
            "recurring_slot_id",
            "local_date",
            "class_type_name",
            "fee_amount_minor",
            "fee_unit",
            "fee_scope",
            "players_per_court",
            "players_per_coach",
            "source_active",
            "is_closed",
        ):
            batch.drop_column(column)
        batch.alter_column("venue_name", existing_type=sa.String(120), nullable=False)
    op.drop_table("monthly_plans")
