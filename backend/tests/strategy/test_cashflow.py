from decimal import Decimal
from datetime import UTC, datetime, timedelta
import uuid

import pytest

from app.models.enums import OrderSide, OrderStatus, StrategyType
from app.strategy.engine import GridEngine
from app.strategy.paper_executor import PaperExecutor
from app.strategy.types import GridParams, GridState, LiveOrder


class WholeUnitPaperExecutor(PaperExecutor):
    """Models a market whose base-asset quantity step is one whole unit."""

    def normalize_amount(self, amount: Decimal) -> Decimal:
        return amount.to_integral_value(rounding="ROUND_DOWN")

    def normalize_amount_up(self, amount: Decimal) -> Decimal:
        return amount.to_integral_value(rounding="ROUND_UP")


@pytest.mark.asyncio
async def test_cashflow_keeps_parent_total_after_exchange_quantity_rounding() -> None:
    params = GridParams(
        strategy=StrategyType.CASHFLOW,
        lot_size=Decimal("23.99"),
        profit_step=Decimal("0.01"), grid_step=Decimal("0.01"),
        levels_below=1, levels_above=1, cashflow_sublot_count=4,
    )
    executor = WholeUnitPaperExecutor(
        initial_base=Decimal("100"), initial_quote=Decimal("1000"),
        bid=Decimal("1"), ask=Decimal("1"),
    )

    state = await GridEngine(params, executor).build_initial_grid(Decimal("1"))

    # 24 / 4 is exact here. More importantly, the test guards against the
    # former 23.99 -> four 5s loss on markets with a whole-unit LOT_SIZE.
    assert [order.amount for order in state.orders if order.side == OrderSide.BUY] == [Decimal("6")] * 4
    assert sum(order.amount for order in state.orders if order.side == OrderSide.BUY) == Decimal("24")


@pytest.mark.asyncio
async def test_cashflow_splits_simple_levels_into_durable_sublots() -> None:
    params = GridParams(
        strategy=StrategyType.CASHFLOW,
        lot_size=Decimal("0.12"),
        profit_step=Decimal("20"), grid_step=Decimal("100"),
        levels_below=1, levels_above=1,
        cashflow_sublot_count=3, cashflow_time_shift_sec=10,
    )
    executor = PaperExecutor(
        initial_base=Decimal("1"), initial_quote=Decimal("10000"),
        bid=Decimal("1000"), ask=Decimal("1000"),
    )
    engine = GridEngine(params, executor)

    state = await engine.build_initial_grid(Decimal("1000"))

    assert len(state.orders) == 6
    assert all(order.status == OrderStatus.PENDING for order in state.orders)
    assert await executor.get_open_orders() == []
    assert sum(order.amount for order in state.orders if order.side.value == "buy") == Decimal("0.12")
    assert sum(order.amount for order in state.orders if order.side.value == "sell") == Decimal("0.12")

    first_due = min(order.scheduled_at for order in state.orders if order.scheduled_at is not None)
    assert all(order.scheduled_at == first_due for order in state.orders)
    await engine.tick(state, first_due)
    assert len(await executor.get_open_orders() or []) == 6
    assert all(order.status == OrderStatus.PLACED for order in state.orders)


@pytest.mark.asyncio
async def test_cashflow_does_not_change_simple_initial_execution() -> None:
    params = GridParams(
        strategy=StrategyType.SIMPLE,
        lot_size=Decimal("0.1"), profit_step=Decimal("20"), grid_step=Decimal("100"),
        levels_below=1, levels_above=1,
    )
    executor = PaperExecutor(initial_base=Decimal("1"), initial_quote=Decimal("10000"))
    state = await GridEngine(params, executor).build_initial_grid(Decimal("1000"))

    assert len(state.orders) == 2
    assert all(order.status == OrderStatus.PLACED for order in state.orders)
    assert all(order.scheduled_at is None for order in state.orders)


@pytest.mark.asyncio
async def test_cashflow_allows_positive_step_when_explicit_fee_is_zero() -> None:
    params = GridParams(
        strategy=StrategyType.CASHFLOW,
        lot_size=Decimal("0.12"), profit_step=Decimal("0.00001"), grid_step=Decimal("0.00001"),
        levels_below=1, levels_above=1, fee=Decimal("0"),
    )
    executor = PaperExecutor(initial_base=Decimal("1"), initial_quote=Decimal("10000"), bid=Decimal("1"), ask=Decimal("1"))

    state = await GridEngine(params, executor).build_initial_grid(Decimal("1"))

    assert len(state.orders) == 2
    assert all(order.status == OrderStatus.PENDING for order in state.orders)


@pytest.mark.asyncio
async def test_cashflow_does_not_rebuild_complete_grid_at_boundary() -> None:
    params = GridParams(
        strategy=StrategyType.CASHFLOW,
        lot_size=Decimal("0.1"), profit_step=Decimal("20"), grid_step=Decimal("100"),
        levels_below=1, levels_above=1, rebuild_timeout_sec=0,
    )
    executor = PaperExecutor(initial_base=Decimal("1"), initial_quote=Decimal("10000"), bid=Decimal("1300"), ask=Decimal("1300"))
    engine = GridEngine(params, executor)
    state = await engine.build_initial_grid(Decimal("1000"))

    # A Simple grid would rebuild here; Cashflow keeps the existing sublots
    # and their independent cycles without demanding the parent capital again.
    now = datetime.now(UTC)
    result = await engine.tick(state, now)

    assert result is state
    # Central replaces the boundary branch; it is not an extra parent lot.
    assert len(state.orders) == 3
    assert state.cashflow_central_lot_placed is True


@pytest.mark.asyncio
async def test_cashflow_reissues_each_sublot_after_its_own_timer_at_same_amount() -> None:
    params = GridParams(
        strategy=StrategyType.CASHFLOW,
        lot_size=Decimal("1"), lot_quote=Decimal("15"),
        profit_step=Decimal("0.01"), grid_step=Decimal("0.02"),
        levels_below=1, levels_above=1, fee=Decimal("0"),
        cashflow_sublot_count=3, cashflow_time_shift_sec=20,
    )
    executor = PaperExecutor(
        initial_base=Decimal("100"), initial_quote=Decimal("100"),
        bid=Decimal("2"), ask=Decimal("2"), fee=Decimal("0"),
    )
    engine = GridEngine(params, executor)
    filled_at = datetime.now(UTC)
    # This is one branch of the 15 USDT parent lot: 15 / 3 = 5 USDC.
    filled_sell = LiveOrder(
        id=uuid.uuid4(), side=OrderSide.SELL,
        price=Decimal("1"), price_sell=Decimal("1.01"), amount=Decimal("5"),
        status=OrderStatus.PLACED, exchange_order_id="cashflow-branch-1",
        grid_index=7, filled_at=filled_at,
    )
    state = GridState(
        center_price=Decimal("1"), orders=[filled_sell],
        cashflow_reference_price=Decimal("1"), cashflow_central_lot_placed=True,
    )

    await engine.on_order_filled(state, filled_sell)

    pending = [order for order in state.orders if order.status == OrderStatus.PENDING]
    assert len(pending) == 1
    assert pending[0].side == OrderSide.BUY
    assert pending[0].amount == Decimal("5")
    assert pending[0].grid_index == 7
    assert pending[0].scheduled_at == filled_at + timedelta(seconds=20)

    await engine.tick(state, filled_at + timedelta(seconds=19))
    assert await executor.get_open_orders() == []

    await engine.tick(state, filled_at + timedelta(seconds=20))
    open_orders = await executor.get_open_orders()
    assert open_orders is not None
    assert len(open_orders) == 1
    assert open_orders[0]["side"] == "buy"
    assert Decimal(open_orders[0]["amount"]) == Decimal("5")


@pytest.mark.asyncio
async def test_cashflow_places_central_parent_lot_after_first_fill() -> None:
    params = GridParams(
        strategy=StrategyType.CASHFLOW,
        lot_size=Decimal("1"), lot_quote=Decimal("15"),
        profit_step=Decimal("0.01"), grid_step=Decimal("0.02"),
        levels_below=1, levels_above=1, fee=Decimal("0"),
        cashflow_sublot_count=3, cashflow_time_shift_sec=20,
    )
    engine = GridEngine(params, PaperExecutor(initial_base=Decimal("100"), initial_quote=Decimal("100"), fee=Decimal("0")))
    filled_at = datetime.now(UTC)
    first_lower_buy = LiveOrder(
        id=uuid.uuid4(), side=OrderSide.BUY,
        price=Decimal("0.98"), price_sell=Decimal("0.99"), amount=Decimal("5"),
        status=OrderStatus.PLACED, exchange_order_id="base-branch-1",
        grid_index=0, filled_at=filled_at,
    )
    boundary = [LiveOrder(
        id=uuid.uuid4(), side=OrderSide.SELL,
        price=Decimal("1.01"), price_sell=Decimal("1.02"), amount=Decimal("5"),
        status=OrderStatus.PLACED, exchange_order_id=f"boundary-{index}", grid_index=index + 1,
    ) for index in range(3)]
    state = GridState(
        center_price=Decimal("1"), orders=[first_lower_buy, *boundary],
        cashflow_reference_price=Decimal("1"),
    )

    await engine.on_order_filled(state, first_lower_buy)

    central = [order for order in state.orders if order.grid_index in {1, 2, 3}]
    assert state.cashflow_central_lot_placed is True
    assert len(central) == 3
    assert all(order.side == OrderSide.SELL for order in central)
    assert all(order.amount == Decimal("5") for order in central)
    assert all(order.price_sell == Decimal("1") for order in central)
    assert [order.scheduled_at for order in central] == [
        filled_at + timedelta(seconds=20),
        filled_at + timedelta(seconds=20),
        filled_at + timedelta(seconds=20),
    ]


@pytest.mark.asyncio
async def test_cashflow_first_fill_does_not_duplicate_central_price() -> None:
    """With profit equal to step, the first mirror would otherwise overlap central."""
    params = GridParams(strategy=StrategyType.CASHFLOW, lot_size=Decimal("6"),
        profit_step=Decimal("0.00001"), grid_step=Decimal("0.00001"),
        levels_below=1, levels_above=1, fee=Decimal("0"), cashflow_sublot_count=1,
        cashflow_time_shift_sec=15)
    engine = GridEngine(params, PaperExecutor(initial_base=Decimal("100"), initial_quote=Decimal("100"), fee=Decimal("0")))
    now = datetime.now(UTC)
    source = LiveOrder(id=uuid.uuid4(), side=OrderSide.BUY, price=Decimal("0.99999"), price_sell=Decimal("1"), amount=Decimal("6"), status=OrderStatus.PLACED, exchange_order_id="source", grid_index=0, filled_at=now)
    boundary = LiveOrder(id=uuid.uuid4(), side=OrderSide.SELL, price=Decimal("1"), price_sell=Decimal("1.00001"), amount=Decimal("6"), status=OrderStatus.PLACED, exchange_order_id="boundary", grid_index=1)
    state = GridState(center_price=Decimal("1"), orders=[source, boundary], cashflow_reference_price=Decimal("1"))
    await engine.on_order_filled(state, source)
    active_at_center = [o for o in state.orders if o.side == OrderSide.SELL and o.status == OrderStatus.PENDING and o.price_sell == Decimal("1")]
    assert len(active_at_center) == 1
