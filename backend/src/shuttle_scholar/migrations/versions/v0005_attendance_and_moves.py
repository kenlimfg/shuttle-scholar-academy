"""Preserve attendance, booking prices, and single-successor movement chains."""

from typing import Any

import sqlalchemy as sa
from alembic import op

revision = "0005_attendance_and_moves"
down_revision = "0004_lesson_resources"
branch_labels: tuple[str, ...] | None = None
depends_on: str | None = None


def upgrade() -> None:
    op.add_column(
        "lessons", sa.Column("attendance_version", sa.Integer(), nullable=False, server_default="1")
    )
    columns: list[sa.Column[Any]] = [
        sa.Column("operational_added", sa.Boolean(), nullable=False, server_default="0"),
        sa.Column(
            "kind",
            sa.String(12),
            sa.CheckConstraint("kind IN ('regular', 'trial', 'ad_hoc')", name="participant_kind"),
            nullable=False,
            server_default="regular",
        ),
        sa.Column(
            "attendance_status",
            sa.String(12),
            sa.CheckConstraint(
                "attendance_status IN ('unmarked', 'present', 'absent')",
                name="participant_attendance",
            ),
            nullable=False,
            server_default="unmarked",
        ),
        sa.Column("attendance_note", sa.String(2000), nullable=False, server_default=""),
        sa.Column(
            "booking_status",
            sa.String(12),
            sa.CheckConstraint("booking_status IN ('booked', 'moved')", name="participant_booking"),
            nullable=False,
            server_default="booked",
        ),
        sa.Column("root_participant_id", sa.String(36)),
        sa.Column(
            "fee_amount_minor",
            sa.BigInteger(),
            sa.CheckConstraint("fee_amount_minor >= 0", name="participant_fee"),
        ),
        sa.Column("fee_unit", sa.String(10), nullable=False, server_default="lesson"),
        sa.Column("fee_scope", sa.String(10), nullable=False, server_default="student"),
        sa.Column("fee_currency", sa.String(3), nullable=False, server_default="SGD"),
        sa.Column(
            "fee_duration_minutes",
            sa.Integer(),
            sa.CheckConstraint("fee_duration_minutes > 0", name="participant_fee_duration"),
            nullable=False,
            server_default="60",
        ),
    ]
    for column in columns:
        op.add_column("lesson_participants", column)
    op.execute(
        "UPDATE lesson_participants SET "
        "(fee_amount_minor, fee_unit, fee_scope, fee_currency, fee_duration_minutes) = "
        "(SELECT lessons.fee_amount_minor, COALESCE(lessons.fee_unit, 'lesson'), "
        "COALESCE(lessons.fee_scope, 'student'), "
        "COALESCE(monthly_plans.currency, businesses.currency), "
        "CAST(ROUND((julianday(lessons.ends_at) - julianday(lessons.starts_at)) * 1440) "
        "AS INTEGER) "
        "FROM lessons JOIN businesses ON businesses.id = lessons.business_id "
        "LEFT JOIN monthly_plans ON monthly_plans.id = lessons.monthly_plan_id "
        "AND monthly_plans.business_id = lessons.business_id "
        "WHERE lessons.id = lesson_participants.lesson_id "
        "AND lessons.business_id = lesson_participants.business_id)"
    )
    op.create_table(
        "participant_moves",
        sa.Column("source_participant_id", sa.String(36), primary_key=True),
        sa.Column("business_id", sa.String(36), primary_key=True),
        sa.Column("target_participant_id", sa.String(36), nullable=False),
        sa.Column("root_participant_id", sa.String(36), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        *[
            sa.ForeignKeyConstraint(
                [column, "business_id"],
                ["lesson_participants.id", "lesson_participants.business_id"],
            )
            for column in ("source_participant_id", "target_participant_id", "root_participant_id")
        ],
        sa.UniqueConstraint("target_participant_id", "business_id", name="move_single_predecessor"),
        sa.CheckConstraint("source_participant_id != target_participant_id", name="move_distinct"),
    )


def downgrade() -> None:
    raise RuntimeError("Restore a pre-upgrade backup instead of discarding attendance history.")
