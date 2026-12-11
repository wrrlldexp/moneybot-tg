"""Persist explicit fee rate per grid.

Revision ID: 20261211_0012
Revises: 20261210_0011
"""

from alembic import op
import sqlalchemy as sa


revision = "20261211_0012"
down_revision = "20261210_0011"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # Existing grids retain the historic 0.1% calculation exactly. New grids
    # may explicitly use zero where their exchange/account fee is zero.
    op.add_column(
        "grids",
        sa.Column("fee_rate", sa.Numeric(12, 10), server_default="0.001", nullable=False),
    )


def downgrade() -> None:
    op.drop_column("grids", "fee_rate")
