"""Bind grids to their execution market; historical grids use spot."""
from alembic import op
import sqlalchemy as sa

revision = "20261222_0014"
down_revision = "20261212_0013"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("grids", sa.Column("market_mode", sa.String(16), nullable=False, server_default="spot"))
    op.add_column("grids", sa.Column("margin_auto_borrow", sa.Boolean(), nullable=False, server_default=sa.false()))
    for field in ("margin_max_debt_quote", "margin_min_level"):
        op.add_column("grids", sa.Column(field, sa.Numeric(20, 8)))


def downgrade() -> None:
    for field in ("margin_min_level", "margin_max_debt_quote", "margin_auto_borrow"):
        op.drop_column("grids", field)
    op.drop_column("grids", "market_mode")
