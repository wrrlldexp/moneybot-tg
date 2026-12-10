"""Add isolated cashflow strategy configuration and durable sublot scheduling.

Revision ID: 20261210_0011
Revises: 20261007_0010
"""

from alembic import op
import sqlalchemy as sa


revision = "20261210_0011"
down_revision = "20261007_0010"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # PostgreSQL enum changes are additive, so existing strategies retain
    # their values and behaviour exactly.
    op.execute("ALTER TYPE strategy_type ADD VALUE IF NOT EXISTS 'cashflow'")
    op.add_column(
        "grids",
        sa.Column("cashflow_sublot_count", sa.Integer(), server_default="1", nullable=False),
    )
    op.add_column(
        "grids",
        sa.Column("cashflow_time_shift_sec", sa.Integer(), server_default="0", nullable=False),
    )
    op.add_column("grid_orders", sa.Column("scheduled_at", sa.DateTime(timezone=True), nullable=True))


def downgrade() -> None:
    # Do not remove the enum value: PostgreSQL enum removal requires a table
    # rewrite and would risk existing production grids.
    op.drop_column("grid_orders", "scheduled_at")
    op.drop_column("grids", "cashflow_time_shift_sec")
    op.drop_column("grids", "cashflow_sublot_count")
