"""Keep advance notice distinct from both attendance and original billing selections."""

import sqlalchemy as sa
from alembic import op

revision = "0011_advance_notice"
down_revision = "0010_monthly_replies"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "lesson_participants",
        sa.Column("advance_notice", sa.Boolean(), nullable=False, server_default=sa.false()),
    )


def downgrade() -> None:
    raise RuntimeError("Restore a pre-upgrade backup to retain the original booking history.")
