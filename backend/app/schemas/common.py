"""Общие схемы."""

from datetime import datetime
from decimal import Decimal
from uuid import UUID

from pydantic import BaseModel, ConfigDict

from app.models.enums import (
    GridMode,
    GridStatus,
    OrderSide,
    OrderStatus,
    StrategyType,
    TradeEventType,
    UserRole,
)


class ORMModel(BaseModel):
    model_config = ConfigDict(from_attributes=True)


class UserSummary(ORMModel):
    id: UUID
    email: str
    full_name: str
    role: UserRole
    is_active: bool
    totp_enabled: bool
    created_at: datetime


class GridOrderResponse(ORMModel):
    id: UUID
    grid_index: int
    side: OrderSide
    status: OrderStatus
    price: Decimal
    price_sell: Decimal
    amount: Decimal
    exchange_order_id: str | None
    prepay: Decimal
    re_buy: bool
    re_sell: bool
    profit: Decimal
    count_complete: int
    created_at: datetime
    filled_at: datetime | None
    scheduled_at: datetime | None


class TradeEventResponse(ORMModel):
    id: int
    event_type: TradeEventType
    price: Decimal | None
    amount: Decimal | None
    pnl_delta: Decimal | None
    payload: dict | None
    created_at: datetime


class GridResponse(ORMModel):
    market_mode: str = "spot"
    margin_auto_borrow: bool = False
    margin_max_debt_quote: Decimal | None = None
    margin_min_level: Decimal | None = None
    margin_interest_hours: int | None = None
    id: UUID
    account_id: UUID
    name: str
    symbol: str
    mode: GridMode
    status: GridStatus
    strategy: StrategyType
    capitalization_enabled: bool
    capitalization_percent: Decimal
    capitalization_max_order_quote: Decimal | None
    lot_size: Decimal
    lot_quote: Decimal | None = None
    profit_step: Decimal
    fee_rate: Decimal
    grid_step: Decimal
    levels_above: int
    levels_below: int
    cashflow_sublot_count: int
    cashflow_time_shift_sec: int
    cashflow_reference_price: Decimal | None = None
    cashflow_central_lot_placed: bool = False
    rebuild_timeout_sec: int
    last_boundary_hit_at: datetime | None
    # Адаптивные параметры
    adaptive_timer_sec: int
    last_adaptive_at: datetime | None
    prepay_base: Decimal
    prepay_quote: Decimal
    prepay_amount: Decimal
    prepay_base_tail: Decimal
    prepay_quote_tail: Decimal
    adaptive_top_order_idx: int | None
    adaptive_bottom_order_idx: int | None
    # Тик
    tick_interval_sec: float
    # Статистика
    total_trades: int
    realized_pnl: Decimal
    realized_base_pnl: Decimal
    # Авто-конвертация
    auto_convert_to: str | None = None
    unconverted_pnl: Decimal = Decimal("0")
    created_at: datetime
    started_at: datetime | None
    stopped_at: datetime | None
