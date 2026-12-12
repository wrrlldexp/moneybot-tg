"""Persist Cashflow reference and central-lot state.

Revision ID: 20261212_0013
Revises: 20261211_0012
"""

from alembic import op
import sqlalchemy as sa


revision = "20261212_0013"
down_revision = "20261211_0012"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("grids", sa.Column("cashflow_reference_price", sa.Numeric(20, 8), nullable=True))
    op.add_column(
        "grids",
        sa.Column("cashflow_central_lot_placed", sa.Boolean(), server_default=sa.false(), nullable=False),
    )


def downgrade() -> None:
    op.drop_column("grids", "cashflow_central_lot_placed")
    op.drop_column("grids", "cashflow_reference_price")
