"""Persist the grid author's interest estimate horizon."""
from alembic import op
import sqlalchemy as sa

revision = "20261222_0015"
down_revision = "20261222_0014"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("grids", sa.Column("margin_interest_hours", sa.Integer(), nullable=True))


def downgrade() -> None:
    op.drop_column("grids", "margin_interest_hours")
