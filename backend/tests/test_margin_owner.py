import asyncio
from uuid import uuid4

import pytest

from app.services.margin_owner import claim_wallet
from app.services.margin_intent import submit_once


@pytest.mark.asyncio
async def test_concurrent_claim_survives_session_restart(session_factory):
    async def claim(grid_id):
        async with session_factory.begin() as db:
            await claim_wallet(db, "12345", "USDCUSDT", grid_id)
        return grid_id

    ids = [uuid4(), uuid4()]
    results = await asyncio.gather(*(claim(i) for i in ids), return_exceptions=True)
    winners = [r for r in results if r in ids]
    assert len(winners) == 1
    assert sum(isinstance(r, ValueError) for r in results) == 1
    assert await claim(winners[0]) == winners[0]


@pytest.mark.asyncio
async def test_lost_response_cannot_repeat_borrow(session_factory):
    grid_id = uuid4()
    async with session_factory.begin() as db:
        await claim_wallet(db, "12345", "USDCUSDT", grid_id)
    calls = []

    async def lost():
        calls.append(1)
        raise TimeoutError()

    kwargs = dict(grid_id=grid_id, uid="12345", market="USDCUSDT",
                  operation="borrow", request={"asset": "USDT", "amount": "5"}, submit=lost)
    intent_id = uuid4()
    with pytest.raises(TimeoutError):
        await submit_once(session_factory, intent_id=intent_id, **kwargs)
    for retry_id in (intent_id, uuid4()):
        with pytest.raises(ValueError):
            await submit_once(session_factory, intent_id=retry_id, **kwargs)
    assert calls == [1]
