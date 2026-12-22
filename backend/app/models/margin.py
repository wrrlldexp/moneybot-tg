"""Persistent ownership of a Binance isolated wallet across worker restarts."""
from uuid import UUID

from sqlalchemy import ForeignKey, String, Uuid, JSON
from sqlalchemy.orm import Mapped, mapped_column

from app.db import Base


class IsolatedWalletOwner(Base):
    __tablename__ = "isolated_wallet_owners"

    # Exchange-issued identifiers, so two API keys for one UID share the lock.
    binance_uid: Mapped[str] = mapped_column(String(64), primary_key=True)
    market_id: Mapped[str] = mapped_column(String(32), primary_key=True)
    grid_id: Mapped[UUID] = mapped_column(
        Uuid(), ForeignKey("grids.id", ondelete="RESTRICT"), unique=True, nullable=False
    )


class MarginIntent(Base):
    __tablename__ = "margin_intents"

    id: Mapped[UUID] = mapped_column(Uuid(), primary_key=True)
    grid_id: Mapped[UUID] = mapped_column(Uuid(), ForeignKey("grids.id", ondelete="RESTRICT"), index=True)
    operation: Mapped[str] = mapped_column(String(20))
    request: Mapped[dict] = mapped_column(JSON())
    state: Mapped[str] = mapped_column(String(20))
    exchange_ref: Mapped[str | None] = mapped_column(String(64))
