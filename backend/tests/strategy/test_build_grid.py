from decimal import Decimal

import pytest

from app.models.enums import OrderSide
from app.strategy.engine import GridEngine
from app.strategy.paper_executor import PaperExecutor
from app.strategy.types import GridParams, OrderResult


@pytest.mark.asyncio
async def test_build_grid_places_expected_orders(engine) -> None:
    state = await engine.build_initial_grid(Decimal("1000"))
    assert len(state.orders) == 6
    buy_orders = [o for o in state.orders if o.side == OrderSide.BUY]
    sell_orders = [o for o in state.orders if o.side == OrderSide.SELL]
    buy_prices = [o.price for o in buy_orders]
    sell_prices = [o.price_sell for o in sell_orders]
    assert buy_prices == [Decimal("900"), Decimal("800"), Decimal("700")]
    # sell: price_sell = center + grid_step * level = 1100, 1200, 1300
    assert sell_prices == [Decimal("1100"), Decimal("1200"), Decimal("1300")]

    # Каждый buy-ордер имеет price_sell = price + profit_step
    for order in buy_orders:
        assert order.price_sell == order.price + Decimal("50")

    # Проверяем grid_index
    for i, order in enumerate(state.orders):
        assert order.grid_index == i


class RejectSecondOrderExecutor(PaperExecutor):
    """Simulates an exchange accepting one level then rejecting the next."""

    async def place_order(self, side, price, amount):  # type: ignore[no-untyped-def]
        if self._counter >= 1:
            return OrderResult(exchange_order_id="", success=False, error="filter_failure")
        return await super().place_order(side, price, amount)


@pytest.mark.asyncio
async def test_initial_build_cancels_created_orders_after_exchange_rejection() -> None:
    executor = RejectSecondOrderExecutor(
        initial_base=Decimal("1"), initial_quote=Decimal("10000"),
        bid=Decimal("1000"), ask=Decimal("1000"),
    )
    params = GridParams(
        lot_size=Decimal("0.1"), profit_step=Decimal("50"), grid_step=Decimal("100"),
        levels_above=1, levels_below=2,
    )

    with pytest.raises(ValueError, match="не создана целиком"):
        await GridEngine(params, executor).build_initial_grid(Decimal("1000"))

    assert await executor.get_open_orders() == []
