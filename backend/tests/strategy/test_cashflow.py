from decimal import Decimal
from datetime import UTC, datetime

import pytest

from app.models.enums import OrderStatus, StrategyType
from app.strategy.engine import GridEngine
from app.strategy.paper_executor import PaperExecutor
from app.strategy.types import GridParams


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
    await engine.tick(state, first_due)
    assert len(await executor.get_open_orders() or []) == 2
    assert sum(order.status == OrderStatus.PLACED for order in state.orders) == 2

    last_due = max(order.scheduled_at for order in state.orders if order.scheduled_at is not None)
    await engine.tick(state, last_due)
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
    assert len(state.orders) == 3  # one fill plus its mirror order
