"""Add owner-managed students, resources, and recurring defaults."""

from typing import Any

import sqlalchemy as sa
from alembic import op

revision = "0002_students_and_resources"
down_revision = "0001_local_accounts"
branch_labels: tuple[str, ...] | None = None
depends_on: str | None = None


def managed_columns() -> list[sa.Column[Any]]:
    return [
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("business_id", sa.String(36), sa.ForeignKey("businesses.id"), primary_key=True),
        sa.Column("name", sa.String(120), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("is_active", sa.Boolean(), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
    ]


def upgrade() -> None:
    op.add_column(
        "businesses", sa.Column("currency", sa.String(3), nullable=False, server_default="SGD")
    )
    op.create_table(
        "students",
        *managed_columns(),
        sa.Column("phone", sa.String(50)),
        sa.Column("email", sa.String(254)),
        sa.Column("guardian_name", sa.String(120)),
        sa.Column("guardian_phone", sa.String(50)),
        sa.Column("guardian_email", sa.String(254)),
        sa.Column("age_group", sa.String(50)),
        sa.Column("level", sa.String(80)),
        sa.Column("notes", sa.String(2000), nullable=False),
        sa.Column("billing_frequency", sa.String(20), nullable=False),
        sa.CheckConstraint(
            "billing_frequency IN ('monthly', 'after_lesson')", name="student_billing"
        ),
    )
    op.create_table(
        "class_types",
        *managed_columns(),
        sa.Column("description", sa.String(2000), nullable=False),
        sa.Column("fee_amount_minor", sa.BigInteger()),
        sa.Column("fee_unit", sa.String(10), nullable=False),
        sa.Column("fee_scope", sa.String(10), nullable=False),
        sa.Column("players_per_court", sa.BigInteger()),
        sa.Column("players_per_coach", sa.BigInteger()),
        sa.CheckConstraint("fee_amount_minor >= 0", name="class_nonnegative_fee"),
        sa.CheckConstraint("fee_unit IN ('lesson', 'hour')", name="class_fee_unit"),
        sa.CheckConstraint("fee_scope IN ('student', 'lesson')", name="class_fee_scope"),
        sa.CheckConstraint("players_per_court > 0", name="class_court_capacity"),
        sa.CheckConstraint("players_per_coach > 0", name="class_coach_capacity"),
    )
    op.create_table(
        "venues",
        *managed_columns(),
        sa.Column("address", sa.String(300), nullable=False),
        sa.Column("notes", sa.String(2000), nullable=False),
    )
    op.create_table(
        "courts",
        *managed_columns(),
        sa.Column("venue_id", sa.String(36), nullable=False),
        sa.Column("court_type", sa.String(120), nullable=False),
        sa.Column("hourly_rate_minor", sa.BigInteger()),
        sa.Column("notes", sa.String(2000), nullable=False),
        sa.ForeignKeyConstraint(["venue_id", "business_id"], ["venues.id", "venues.business_id"]),
        sa.CheckConstraint("hourly_rate_minor >= 0", name="court_nonnegative_rate"),
    )
    op.create_table(
        "coaches",
        *managed_columns(),
        sa.Column("phone", sa.String(50)),
        sa.Column("email", sa.String(254)),
        sa.Column("rate_amount_minor", sa.BigInteger()),
        sa.Column("rate_unit", sa.String(10), nullable=False),
        sa.Column("notes", sa.String(2000), nullable=False),
        sa.CheckConstraint("rate_amount_minor >= 0", name="coach_nonnegative_rate"),
        sa.CheckConstraint("rate_unit IN ('lesson', 'hour')", name="coach_rate_unit"),
    )
    op.create_table(
        "recurring_slots",
        *managed_columns(),
        sa.Column("class_type_id", sa.String(36), nullable=False),
        sa.Column("venue_id", sa.String(36)),
        sa.Column("weekday", sa.Integer(), nullable=False),
        sa.Column("start_time", sa.String(5), nullable=False),
        sa.Column("duration_minutes", sa.Integer(), nullable=False),
        sa.Column("notes", sa.String(2000), nullable=False),
        sa.ForeignKeyConstraint(
            ["class_type_id", "business_id"], ["class_types.id", "class_types.business_id"]
        ),
        sa.ForeignKeyConstraint(["venue_id", "business_id"], ["venues.id", "venues.business_id"]),
        sa.CheckConstraint("weekday BETWEEN 1 AND 7", name="slot_weekday"),
        sa.CheckConstraint("duration_minutes BETWEEN 1 AND 1440", name="slot_duration"),
    )
    op.create_table(
        "student_enrolments",
        sa.Column("business_id", sa.String(36), primary_key=True),
        sa.Column("student_id", sa.String(36), primary_key=True),
        sa.Column("recurring_slot_id", sa.String(36), primary_key=True),
        sa.Column("is_active", sa.Boolean(), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
        sa.ForeignKeyConstraint(
            ["student_id", "business_id"], ["students.id", "students.business_id"]
        ),
        sa.ForeignKeyConstraint(
            ["recurring_slot_id", "business_id"],
            ["recurring_slots.id", "recurring_slots.business_id"],
        ),
    )


def downgrade() -> None:
    for table in (
        "student_enrolments",
        "recurring_slots",
        "coaches",
        "courts",
        "venues",
        "class_types",
        "students",
    ):
        op.drop_table(table)
    op.drop_column("businesses", "currency")
