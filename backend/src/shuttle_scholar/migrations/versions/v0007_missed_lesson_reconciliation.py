"""Track each missed lesson entitlement and its auditable consumption."""

import sqlalchemy as sa
from alembic import op

revision = "0007_missed_lesson_reconciliation"
down_revision = "0006_charges_and_receipts"
branch_labels: tuple[str, ...] | None = None
depends_on: str | None = None


def upgrade() -> None:
    op.create_table(
        "lesson_entitlements",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("business_id", sa.String(36), primary_key=True),
        sa.Column("charge_id", sa.String(36), nullable=False),
        sa.Column("participant_id", sa.String(36), nullable=False),
        sa.Column("student_id", sa.String(36), nullable=False),
        sa.Column("status", sa.String(20), nullable=False),
        sa.Column("amount_minor", sa.BigInteger(), nullable=False),
        sa.Column("waived_minor", sa.BigInteger(), nullable=False),
        sa.Column("currency", sa.String(3), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("replacement_participant_id", sa.String(36)),
        sa.Column("target_bill_id", sa.String(36)),
        sa.ForeignKeyConstraint(
            ["charge_id", "business_id"], ["charges.id", "charges.business_id"]
        ),
        sa.ForeignKeyConstraint(
            ["participant_id", "business_id"],
            ["lesson_participants.id", "lesson_participants.business_id"],
        ),
        sa.ForeignKeyConstraint(
            ["replacement_participant_id", "business_id"],
            ["lesson_participants.id", "lesson_participants.business_id"],
        ),
        sa.ForeignKeyConstraint(
            ["student_id", "business_id"], ["students.id", "students.business_id"]
        ),
        sa.ForeignKeyConstraint(
            ["target_bill_id", "business_id"], ["bills.id", "bills.business_id"]
        ),
        sa.UniqueConstraint("business_id", "charge_id", name="entitlement_original_charge"),
        sa.CheckConstraint(
            "status IN ('available', 'makeup', 'credit_applied', 'cancelled_unpaid', 'reversed')",
            name="entitlement_status",
        ),
        sa.CheckConstraint("amount_minor >= 0 AND waived_minor >= 0", name="entitlement_amounts"),
        sa.CheckConstraint("version > 0", name="entitlement_version"),
    )
    op.create_table(
        "credit_allocations",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("business_id", sa.String(36), primary_key=True),
        sa.Column("entitlement_id", sa.String(36), nullable=False),
        sa.Column("charge_id", sa.String(36), nullable=False),
        sa.Column("amount_minor", sa.BigInteger(), nullable=False),
        sa.Column("is_active", sa.Boolean(), nullable=False),
        sa.ForeignKeyConstraint(
            ["entitlement_id", "business_id"],
            ["lesson_entitlements.id", "lesson_entitlements.business_id"],
        ),
        sa.ForeignKeyConstraint(
            ["charge_id", "business_id"], ["charges.id", "charges.business_id"]
        ),
        sa.CheckConstraint("amount_minor > 0", name="credit_allocation_positive"),
    )
    op.create_table(
        "reconciliation_events",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("business_id", sa.String(36), primary_key=True),
        sa.Column("entitlement_id", sa.String(36), nullable=False),
        sa.Column("action", sa.String(30), nullable=False),
        sa.Column("note", sa.String(2000), nullable=False),
        sa.Column("actor_id", sa.String(36), nullable=False),
        sa.Column("replacement_participant_id", sa.String(36)),
        sa.Column("target_bill_id", sa.String(36)),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.ForeignKeyConstraint(
            ["entitlement_id", "business_id"],
            ["lesson_entitlements.id", "lesson_entitlements.business_id"],
        ),
    )


def downgrade() -> None:
    raise RuntimeError("Restore a pre-upgrade backup instead of discarding reconciliation history.")
