"""Keep one durable owner per Binance UID and isolated market."""
from alembic import op
import sqlalchemy as sa

revision = "20261223_0016"
down_revision = "20261222_0015"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table("isolated_wallet_owners",
                    sa.Column("binance_uid", sa.String(64), primary_key=True),
                    sa.Column("market_id", sa.String(32), primary_key=True),
                    sa.Column("grid_id", sa.Uuid(), sa.ForeignKey("grids.id", ondelete="RESTRICT"),
                              unique=True, nullable=False))
    op.create_table("margin_intents",
                    sa.Column("id", sa.Uuid(), primary_key=True),
                    sa.Column("grid_id", sa.Uuid(), sa.ForeignKey("grids.id", ondelete="RESTRICT"), nullable=False),
                    sa.Column("operation", sa.String(20), nullable=False),
                    sa.Column("request", sa.JSON(), nullable=False),
                    sa.Column("state", sa.String(20), nullable=False),
                    sa.Column("exchange_ref", sa.String(64)))
    op.create_index("ix_margin_intents_grid_id", "margin_intents", ["grid_id"])


def downgrade() -> None:
    bind = op.get_bind()
    if (bind.execute(sa.text("SELECT 1 FROM isolated_wallet_owners LIMIT 1")).first()
            or bind.execute(sa.text("SELECT 1 FROM margin_intents LIMIT 1")).first()):
        raise RuntimeError("Нельзя удалить записи владельцев действующих isolated-счетов")
    op.drop_table("margin_intents")
    op.drop_table("isolated_wallet_owners")
