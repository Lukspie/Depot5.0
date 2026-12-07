"""electric van predictive maintenance: maintenance role, predictions, actions (phase 8)

Revision ID: c6139942e51a
Revises: a3c7e9f1b5d2
Create Date: 2026-12-02 12:00:00.000000
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "c6139942e51a"
down_revision: str | None = "a3c7e9f1b5d2"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

OLD_ROLES = ("admin", "dispatcher", "operator", "security", "courier")


def upgrade() -> None:
    # PostgreSQL 12+ allows ADD VALUE inside the migration transaction (the value is not used here)
    op.execute("ALTER TYPE user_role ADD VALUE IF NOT EXISTS 'maintenance'")
    op.create_table(
        "van_health_predictions",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column(
            "vehicle_id",
            sa.Integer(),
            sa.ForeignKey("vehicles.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("status", sa.String(16), nullable=False),
        sa.Column("soc", sa.Float(), nullable=False),
        sa.Column("readings", sa.JSON(), nullable=False),
        sa.Column("failure_prob", sa.Float(), nullable=False),
        sa.Column("failure", sa.Boolean(), nullable=False),
        sa.Column("rul_days", sa.Float(), nullable=False),
        sa.Column("health", sa.Float(), nullable=False),
        sa.Column("component", sa.String(16), nullable=False),
        sa.Column("stress", sa.JSON(), nullable=False),
        sa.Column("recommendation", sa.String(16), nullable=False),
        sa.UniqueConstraint("vehicle_id", "at"),
    )
    op.create_index(
        "ix_van_health_predictions_vehicle_id", "van_health_predictions", ["vehicle_id"]
    )
    op.create_index("ix_van_health_predictions_at", "van_health_predictions", ["at"])
    op.create_table(
        "van_maintenance_actions",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column(
            "vehicle_id",
            sa.Integer(),
            sa.ForeignKey("vehicles.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("kind", sa.String(16), nullable=False),
        sa.Column("component", sa.String(16), nullable=False),
        sa.Column("status", sa.String(16), nullable=False),
        sa.Column("failure_prob", sa.Float(), nullable=False),
        sa.Column("rul_days", sa.Float(), nullable=False),
        sa.Column("priority", sa.String(8), nullable=False),
        sa.Column("expected_cost_eur", sa.Float(), nullable=False),
        sa.Column("options", sa.JSON(), nullable=False),
        sa.Column("reason", sa.Text(), nullable=False),
        sa.Column("deadline", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("decided_by", sa.Integer(), sa.ForeignKey("users.id"), nullable=True),
        sa.Column("decided_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("done_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("note", sa.Text(), nullable=True),
        sa.Column("repair_minutes", sa.Integer(), nullable=True),
    )
    op.create_index("ix_van_actions_open", "van_maintenance_actions", ["vehicle_id", "status"])


def downgrade() -> None:
    op.drop_index("ix_van_actions_open", table_name="van_maintenance_actions")
    op.drop_table("van_maintenance_actions")
    op.drop_index("ix_van_health_predictions_at", table_name="van_health_predictions")
    op.drop_index("ix_van_health_predictions_vehicle_id", table_name="van_health_predictions")
    op.drop_table("van_health_predictions")
    # an enum value cannot be dropped: recreate the type without it (maintenance users go first)
    maint = "SELECT id FROM users WHERE role = 'maintenance'"
    op.execute(f"UPDATE alerts SET acknowledged_by = NULL WHERE acknowledged_by IN ({maint})")
    op.execute("DELETE FROM users WHERE role = 'maintenance'")  # their sessions cascade
    op.execute("ALTER TYPE user_role RENAME TO user_role_old")
    op.execute(f"CREATE TYPE user_role AS ENUM ({', '.join(repr(r) for r in OLD_ROLES)})")
    op.execute("ALTER TABLE users ALTER COLUMN role TYPE user_role USING role::text::user_role")
    op.execute("DROP TYPE user_role_old")
