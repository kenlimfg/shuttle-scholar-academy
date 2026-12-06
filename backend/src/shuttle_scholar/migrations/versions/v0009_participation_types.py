"""Add editable participation labels without changing historical booking prices."""

import sqlalchemy as sa
from alembic import op

revision = "0009_participation_types"
down_revision = "0008_lesson_figures"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "participation_types",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("business_id", sa.String(36), primary_key=True),
        sa.Column("name", sa.String(120), nullable=False),
        sa.Column("kind", sa.String(12), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("is_active", sa.Boolean(), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
        sa.ForeignKeyConstraint(["business_id"], ["businesses.id"]),
        sa.CheckConstraint(
            "kind IN ('regular', 'trial', 'ad_hoc')", name="participation_type_kind"
        ),
        sa.UniqueConstraint("business_id", "name", name="participation_type_name"),
    )
    for kind, name in (("regular", "Regular"), ("ad_hoc", "Ad hoc"), ("trial", "Trial")):
        op.execute(
            sa.text(
                "INSERT INTO participation_types "
                "(id, business_id, name, kind, version, is_active, created_at, updated_at) "
                "SELECT :kind, id, :name, :kind, 1, 1, CURRENT_TIMESTAMP, CURRENT_TIMESTAMP "
                "FROM businesses"
            ).bindparams(kind=kind, name=name)
        )
    op.execute(
        "CREATE TRIGGER business_participation_types AFTER INSERT ON businesses BEGIN "
        "INSERT INTO participation_types "
        "(id, business_id, name, kind, version, is_active, created_at, updated_at) VALUES "
        "('regular', NEW.id, 'Regular', 'regular', 1, 1, CURRENT_TIMESTAMP, CURRENT_TIMESTAMP), "
        "('ad_hoc', NEW.id, 'Ad hoc', 'ad_hoc', 1, 1, CURRENT_TIMESTAMP, CURRENT_TIMESTAMP), "
        "('trial', NEW.id, 'Trial', 'trial', 1, 1, CURRENT_TIMESTAMP, CURRENT_TIMESTAMP); END"
    )
    op.create_table(
        "participant_type_assignments",
        sa.Column("participant_id", sa.String(36), primary_key=True),
        sa.Column("business_id", sa.String(36), primary_key=True),
        sa.Column("participation_type_id", sa.String(36), nullable=False),
        sa.ForeignKeyConstraint(
            ["participant_id", "business_id"],
            ["lesson_participants.id", "lesson_participants.business_id"],
        ),
        sa.ForeignKeyConstraint(
            ["participation_type_id", "business_id"],
            ["participation_types.id", "participation_types.business_id"],
        ),
    )


def downgrade() -> None:
    raise RuntimeError("Restore a pre-upgrade backup instead of discarding participation types.")
