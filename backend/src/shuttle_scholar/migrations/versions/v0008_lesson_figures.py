"""Record explicit lesson and monthly expenses without altering existing finances."""

import sqlalchemy as sa
from alembic import op

revision = "0008_lesson_figures"
down_revision = "0007_missed_lesson_reconciliation"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "expenses",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("business_id", sa.String(36), primary_key=True),
        sa.Column("request_key", sa.String(100), nullable=False),
        sa.Column("fingerprint", sa.String(64), nullable=False),
        sa.Column("month", sa.String(7), nullable=False),
        sa.Column("lesson_id", sa.String(64), nullable=True),
        sa.Column("description", sa.String(120), nullable=False),
        sa.Column("amount_minor", sa.BigInteger(), nullable=False),
        sa.Column("currency", sa.String(3), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("is_reversed", sa.Boolean(), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
        sa.ForeignKeyConstraint(["business_id"], ["businesses.id"]),
        sa.ForeignKeyConstraint(
            ["lesson_id", "business_id"], ["lessons.id", "lessons.business_id"]
        ),
        sa.UniqueConstraint("business_id", "request_key", name="expense_request"),
        sa.CheckConstraint(
            "amount_minor > 0 AND amount_minor <= 9007199254740991", name="expense_amount"
        ),
        sa.CheckConstraint("version > 0", name="expense_version"),
    )


def downgrade() -> None:
    raise RuntimeError("Restore a pre-upgrade backup instead of discarding expense history.")
