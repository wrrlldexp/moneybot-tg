"""Single submission of an identified financial operation; ambiguous results require reconciliation."""
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from app.models.margin import IsolatedWalletOwner, MarginIntent


async def submit_once(sessions, *, intent_id: UUID, grid_id: UUID, uid: str, market: str,
                      operation: str, request: dict, submit) -> str:
    async with sessions.begin() as db:
        owner = await db.scalar(select(IsolatedWalletOwner).where(
            IsolatedWalletOwner.binance_uid == uid, IsolatedWalletOwner.market_id == market
        ).with_for_update())
        if owner is None or owner.grid_id != grid_id:
            raise ValueError("Сетка не владеет isolated-счётом")
        prior = await db.get(MarginIntent, intent_id)
        if prior:
            if prior.grid_id != grid_id or prior.operation != operation or prior.request != request:
                raise ValueError("Конфликт параметров операции")
            if prior.state == "confirmed":
                return prior.exchange_ref
            raise ValueError("Требуется сверка ранее отправленной операции")
        unresolved = await db.scalar(select(MarginIntent.id).where(
            MarginIntent.grid_id == grid_id, MarginIntent.state == "submitting").limit(1))
        if unresolved:
            raise ValueError("Есть неподтверждённая операция по этой сетке")
        db.add(MarginIntent(id=intent_id, grid_id=grid_id, operation=operation,
                            request=request, state="submitting"))
        try:
            await db.flush()
        except IntegrityError as exc:
            raise ValueError("Операция уже зарегистрирована") from exc
    # Intent is durable before the first network write. No automatic retry here.
    reference = await submit()
    if not reference:
        raise ValueError("Биржа не вернула идентификатор операции")
    async with sessions.begin() as db:
        row = await db.get(MarginIntent, intent_id, with_for_update=True)
        row.exchange_ref = str(reference)
        row.state = "confirmed"
    return str(reference)
