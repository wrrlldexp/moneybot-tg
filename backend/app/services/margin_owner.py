"""Claim inside the caller's transaction, before any exchange-side mutation."""
from uuid import UUID

from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.margin import IsolatedWalletOwner


async def claim_wallet(db: AsyncSession, uid: str, market_id: str, grid_id: UUID) -> None:
    if not uid or not uid.isascii() or not uid.isdigit() or not market_id.isascii() or not market_id.isalnum():
        raise ValueError("Нет подтверждённых идентификаторов Binance")
    key = (uid, market_id.upper())
    try:
        async with db.begin_nested():
            db.add(IsolatedWalletOwner(binance_uid=key[0], market_id=key[1], grid_id=grid_id))
            await db.flush()
    except IntegrityError:
        owner = await db.get(IsolatedWalletOwner, key)
        if owner is None:
            raise
        if owner.grid_id != grid_id:
            raise ValueError("Isolated-счёт пары уже закреплён за другой сеткой") from None
