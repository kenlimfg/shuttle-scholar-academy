"""Preserve dated resource allocations and their rate snapshots."""

import sqlalchemy as sa
from alembic import op

revision = "0004_lesson_resources"
down_revision = "0003_monthly_plans"
branch_labels: tuple[str, ...] | None = None
depends_on: str | None = None


def upgrade() -> None:
    # Add columns without rebuilding the parent table of existing participant snapshots.
    op.add_column("lessons", sa.Column("venue_id", sa.String(36)))
    op.add_column(
        "lessons", sa.Column("resource_version", sa.Integer(), nullable=False, server_default="1")
    )
    op.add_column("lessons", sa.Column("players_per_court_override", sa.BigInteger()))
    op.add_column("lessons", sa.Column("players_per_coach_override", sa.BigInteger()))
    op.execute(
        "UPDATE lessons SET venue_id = (SELECT venues.id FROM recurring_slots "
        "JOIN venues ON venues.id = recurring_slots.venue_id "
        "AND venues.business_id = recurring_slots.business_id "
        "WHERE recurring_slots.id = lessons.recurring_slot_id "
        "AND recurring_slots.business_id = lessons.business_id "
        "AND venues.name = lessons.venue_name)"
    )
    op.create_table(
        "lesson_resources",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("business_id", sa.String(36), nullable=False),
        sa.Column("lesson_id", sa.String(64), nullable=False),
        sa.Column("court_id", sa.String(36)),
        sa.Column("coach_id", sa.String(36)),
        sa.Column("name", sa.String(120), nullable=False),
        sa.Column("venue_name", sa.String(120)),
        sa.Column("status", sa.String(12), nullable=False),
        sa.Column("rate_amount_minor", sa.BigInteger()),
        sa.Column("rate_unit", sa.String(10), nullable=False),
        sa.Column("override_amount_minor", sa.BigInteger()),
        sa.Column("override_unit", sa.String(10)),
        sa.ForeignKeyConstraint(
            ["lesson_id", "business_id"], ["lessons.id", "lessons.business_id"]
        ),
        sa.ForeignKeyConstraint(["court_id", "business_id"], ["courts.id", "courts.business_id"]),
        sa.ForeignKeyConstraint(["coach_id", "business_id"], ["coaches.id", "coaches.business_id"]),
        sa.UniqueConstraint("lesson_id", "business_id", "court_id"),
        sa.UniqueConstraint("lesson_id", "business_id", "coach_id"),
        sa.CheckConstraint(
            "(court_id IS NOT NULL AND coach_id IS NULL) OR "
            "(court_id IS NULL AND coach_id IS NOT NULL)",
            name="lesson_resource_kind",
        ),
        sa.CheckConstraint("status IN ('proposed', 'confirmed')", name="lesson_resource_status"),
        sa.CheckConstraint("rate_unit IN ('hour', 'lesson')", name="lesson_resource_rate_unit"),
        sa.CheckConstraint("rate_amount_minor >= 0", name="lesson_resource_rate"),
        sa.CheckConstraint(
            "override_unit IN ('hour', 'lesson')", name="lesson_resource_override_unit"
        ),
        sa.CheckConstraint("override_amount_minor >= 0", name="lesson_resource_override_rate"),
    )


def downgrade() -> None:
    raise RuntimeError("Restore a pre-upgrade backup instead of discarding resource snapshots.")
