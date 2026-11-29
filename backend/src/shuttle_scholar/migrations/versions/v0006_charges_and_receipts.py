"""Keep original booking charges, receipt allocations, and durable retry keys."""

import sqlalchemy as sa
from alembic import op

revision = "0006_charges_and_receipts"
down_revision = "0005_attendance_and_moves"
branch_labels: tuple[str, ...] | None = None
depends_on: str | None = None


def upgrade() -> None:
    op.create_table(
        "bills",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("business_id", sa.String(36), primary_key=True),
        sa.Column("group_key", sa.String(120), nullable=False),
        sa.Column("student_id", sa.String(36), nullable=False),
        sa.Column("student_name", sa.String(120), nullable=False),
        sa.Column("month", sa.String(7), nullable=False),
        sa.Column("billing_frequency", sa.String(20), nullable=False),
        sa.Column("currency", sa.String(3), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.ForeignKeyConstraint(
            ["student_id", "business_id"], ["students.id", "students.business_id"]
        ),
        sa.UniqueConstraint("business_id", "group_key", name="bill_group"),
        sa.CheckConstraint(
            "billing_frequency IN ('monthly', 'after_lesson')", name="bill_frequency"
        ),
        sa.CheckConstraint("version > 0", name="bill_version"),
    )
    op.create_table(
        "charges",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("business_id", sa.String(36), primary_key=True),
        sa.Column("bill_id", sa.String(36), nullable=False),
        sa.Column("participant_id", sa.String(36), nullable=False),
        sa.Column("lesson_id", sa.String(64), nullable=False),
        sa.Column("lesson_title", sa.String(120), nullable=False),
        sa.Column("starts_at", sa.DateTime(), nullable=False),
        sa.Column("amount_minor", sa.BigInteger(), nullable=False),
        sa.Column("fee_amount_minor", sa.BigInteger(), nullable=False),
        sa.Column("court_amount_minor", sa.BigInteger(), nullable=False),
        sa.Column("fee_scope", sa.String(10), nullable=False),
        sa.Column("split_count", sa.Integer(), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.ForeignKeyConstraint(["bill_id", "business_id"], ["bills.id", "bills.business_id"]),
        sa.ForeignKeyConstraint(
            ["participant_id", "business_id"],
            ["lesson_participants.id", "lesson_participants.business_id"],
        ),
        sa.ForeignKeyConstraint(
            ["lesson_id", "business_id"], ["lessons.id", "lessons.business_id"]
        ),
        sa.UniqueConstraint("business_id", "participant_id", name="charge_original_booking"),
        sa.CheckConstraint(
            "amount_minor >= 0 AND fee_amount_minor >= 0 AND court_amount_minor >= 0 "
            "AND amount_minor = fee_amount_minor + court_amount_minor",
            name="charge_amounts",
        ),
        sa.CheckConstraint("split_count > 0", name="charge_split_count"),
    )
    op.create_table(
        "receipts",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("business_id", sa.String(36), primary_key=True),
        sa.Column("bill_id", sa.String(36), nullable=False),
        sa.Column("request_key", sa.String(100), nullable=False),
        sa.Column("amount_minor", sa.BigInteger(), nullable=False),
        sa.Column("note", sa.String(2000), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.ForeignKeyConstraint(["bill_id", "business_id"], ["bills.id", "bills.business_id"]),
        sa.UniqueConstraint("business_id", "request_key", name="receipt_request"),
        sa.CheckConstraint("amount_minor > 0", name="receipt_positive_amount"),
    )
    op.create_table(
        "receipt_allocations",
        sa.Column("business_id", sa.String(36), primary_key=True),
        sa.Column("receipt_id", sa.String(36), primary_key=True),
        sa.Column("charge_id", sa.String(36), primary_key=True),
        sa.Column("amount_minor", sa.BigInteger(), nullable=False),
        sa.ForeignKeyConstraint(
            ["receipt_id", "business_id"], ["receipts.id", "receipts.business_id"]
        ),
        sa.ForeignKeyConstraint(
            ["charge_id", "business_id"], ["charges.id", "charges.business_id"]
        ),
        sa.CheckConstraint("amount_minor > 0", name="allocation_positive_amount"),
    )
    op.create_table(
        "billing_requests",
        sa.Column("business_id", sa.String(36), primary_key=True),
        sa.Column("request_key", sa.String(100), primary_key=True),
        sa.Column("bill_id", sa.String(36), nullable=False),
        sa.Column("fingerprint", sa.String(64), nullable=False),
        sa.ForeignKeyConstraint(["bill_id", "business_id"], ["bills.id", "bills.business_id"]),
    )


def downgrade() -> None:
    raise RuntimeError("Restore a pre-upgrade backup instead of discarding financial history.")
