"""Track monthly replies and allow one-date lessons without weekly enrolments."""

import sqlalchemy as sa
from alembic import op

revision = "0010_monthly_replies"
down_revision = "0009_participation_types"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "monthly_plans",
        sa.Column("draft_prepared", sa.Boolean(), nullable=False, server_default="1"),
    )
    # Existing confirmed snapshots must remain billable. Drafts have not been billed.
    op.add_column(
        "lesson_participants",
        sa.Column("reply_confirmed", sa.Boolean(), nullable=False, server_default="1"),
    )
    op.execute(
        "UPDATE lesson_participants AS p SET reply_confirmed = 0 WHERE EXISTS "
        "(SELECT 1 FROM lessons l JOIN monthly_plans m "
        "ON m.id = l.monthly_plan_id AND m.business_id = l.business_id "
        "WHERE l.id = p.lesson_id AND l.business_id = p.business_id AND m.status = 'draft')"
    )
    # SQLite rebuilds the parent table to replace its CHECK constraint; its child rows
    # must retain their exact IDs. Check all references before restoring immediate checks.
    op.execute("PRAGMA defer_foreign_keys = ON")
    with op.batch_alter_table("lessons", recreate="always") as batch:
        batch.add_column(sa.Column("is_one_off", sa.Boolean(), nullable=False, server_default="0"))
        batch.add_column(sa.Column("creation_fingerprint", sa.String(64)))
        batch.drop_constraint("lesson_plan_snapshot", type_="check")
        batch.create_check_constraint(
            "lesson_plan_snapshot",
            "monthly_plan_id IS NULL OR ((recurring_slot_id IS NOT NULL OR is_one_off = 1) "
            "AND local_date IS NOT NULL AND class_type_name IS NOT NULL "
            "AND fee_unit IS NOT NULL AND fee_scope IS NOT NULL)",
        )
    if op.get_bind().execute(sa.text("PRAGMA foreign_key_check")).first() is not None:
        raise RuntimeError("Monthly planning upgrade found an invalid foreign key.")
    op.execute("PRAGMA defer_foreign_keys = OFF")


def downgrade() -> None:
    raise RuntimeError(
        "Restore a pre-upgrade backup to retain monthly replies and one-date lessons."
    )
