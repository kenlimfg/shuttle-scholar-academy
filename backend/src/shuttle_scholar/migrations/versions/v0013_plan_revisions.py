"""Keep pending corrections separate from published monthly plans."""

import sqlalchemy as sa
from alembic import op

revision = "0013_plan_revisions"
down_revision = "0012_usual_coaches"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("monthly_plans", sa.Column("revision", sa.JSON(none_as_null=True), nullable=True))


def downgrade() -> None:
    raise RuntimeError("Restore a pre-upgrade backup to retain pending monthly plan corrections.")
