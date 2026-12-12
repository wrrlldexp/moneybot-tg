"""Типы ядра стратегии."""

from __future__ import annotations

import uuid
from dataclasses import dataclass, field
from datetime import datetime
from decimal import Decimal

from pydantic import BaseModel, ConfigDict, computed_field

from app.models.enums import OrderSide, OrderStatus, StrategyType


class StrategyModel(BaseModel):
    model_config = ConfigDict(arbitrary_types_allowed=True)


class OrderResult(StrategyModel):
    exchange_order_id: str
    success: bool
    error: str | None = None
    # Фактические параметры после округления по правилам биржи.
    price: Decimal | None = None
    amount: Decimal | None = None


class Ticker(StrategyModel):
    bid: Decimal
    ask: Decimal

    @computed_field  # type: ignore[prop-decorator]
    @property
    def mid(self) -> Decimal:
        return (self.bid + self.ask) / Decimal("2")


class Balance(StrategyModel):
    base: Decimal = Decimal("0")
    quote: Decimal = Decimal("0")


class GridParams(StrategyModel):
    strategy: StrategyType = StrategyType.SIMPLE
    lot_size: Decimal
    lot_quote: Decimal | None = None  # Лот в quote-валюте → пересчёт amount по цене
    profit_step: Decimal
    grid_step: Decimal
    levels_above: int
    levels_below: int
    rebuild_timeout_sec: int = 3600
    # Адаптивные параметры (strategy 5, 6)
    adaptive_timer_sec: int = 15
    fee: Decimal = Decimal("0.001")  # Комиссия биржи (0.1% = 0.001)
    capitalization_enabled: bool = False
    capitalization_percent: Decimal = Decimal("100")
    capitalization_max_order_quote: Decimal | None = None
    cashflow_sublot_count: int = 1
    cashflow_time_shift_sec: int = 0


class PlannedOrder(StrategyModel):
    side: OrderSide
    price: Decimal
    amount: Decimal


@dataclass(slots=True)
class LiveOrder:
    id: uuid.UUID
    side: OrderSide
    price: Decimal
    amount: Decimal
    status: OrderStatus
    exchange_order_id: str
    grid_index: int = 0
    price_sell: Decimal = Decimal("0")
    prepay: Decimal = Decimal("0")
    re_buy: bool = False
    re_sell: bool = False
    profit: Decimal = Decimal("0")
    count_complete: int = 0
    created_at: datetime | None = None
    filled_at: datetime | None = None
    scheduled_at: datetime | None = None


@dataclass(slots=True)
class GridState:
    center_price: Decimal
    orders: list[LiveOrder] = field(default_factory=list)
    last_boundary_hit_at: datetime | None = None
    realized_pnl: Decimal = Decimal("0")
    # Для отчётности все стратегии накапливают realized_pnl в quote.
    # Reverse дополнительно накапливает эквивалент прибыли в base.
    realized_base_pnl: Decimal = Decimal("0")
    total_trades: int = 0
    # Адаптивная подсетка
    adaptive_top_idx: int | None = None
    adaptive_bottom_idx: int | None = None
    prepay_base_tail: Decimal = Decimal("0")
    prepay_quote_tail: Decimal = Decimal("0")
    last_adaptive_at: datetime | None = None
    # Cashflow keeps the startup reference and central-lot state separately
    # from transient exchange orders so a restart cannot place it twice.
    cashflow_reference_price: Decimal | None = None
    cashflow_central_lot_placed: bool = False
