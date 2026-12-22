"""Схемы сеток."""

from decimal import Decimal
from uuid import UUID
from typing import Literal

from pydantic import BaseModel, Field, model_validator

from app.models.enums import GridMode, StrategyType
from app.schemas.common import GridOrderResponse, GridResponse, TradeEventResponse


class GridCreate(BaseModel):
    market_mode: Literal["spot", "isolated_margin"] = "spot"
    margin_auto_borrow: bool = False
    margin_interest_hours: int | None = Field(default=None, gt=0, le=2147483647)
    margin_max_debt_quote: Decimal | None = Field(default=None, gt=0, max_digits=20, decimal_places=8)
    margin_min_level: Decimal | None = Field(default=None, gt=1, max_digits=20, decimal_places=8)
    account_id: UUID  # M-7: UUID вместо str — автоматическая валидация 422
    name: str = Field(min_length=1, max_length=100)
    symbol: str = "BTC/USDT"
    mode: GridMode = GridMode.PAPER
    strategy: StrategyType = StrategyType.SIMPLE
    capitalization_enabled: bool = False
    capitalization_percent: Decimal = Field(default=Decimal("100"), gt=0, le=100)
    capitalization_max_order_quote: Decimal | None = Field(default=None, gt=0)
    lot_size: Decimal | None = Field(default=None, gt=0, description="Размер лота в базовой валюте")
    lot_quote: Decimal | None = Field(default=None, gt=0, description="Размер лота в котировочной валюте (USDT) — пересчёт при каждом ордере")

    @model_validator(mode="after")
    def check_lot(self) -> "GridCreate":
        if self.market_mode == "spot" and (self.margin_auto_borrow or self.margin_max_debt_quote or self.margin_min_level or self.margin_interest_hours):
            raise ValueError("Маржинальные настройки доступны только для Isolated Margin")
        if self.margin_auto_borrow and (self.margin_max_debt_quote is None or self.margin_min_level is None):
            raise ValueError("Для автозайма укажите лимит долга и минимальный уровень маржи этой сетки")
        if self.margin_auto_borrow and self.margin_interest_hours is None:
            raise ValueError("Для автозайма укажите горизонт расчёта процентов в часах")
        if not self.lot_size and not self.lot_quote:
            raise ValueError("Укажите lot_size или lot_quote")
        # Если задан lot_quote но не lot_size — ставим заглушку, реальный расчёт по lot_quote в engine
        if self.lot_quote and not self.lot_size:
            self.lot_size = Decimal("0.00000001")
        return self
    profit_step: Decimal = Field(gt=0, description="Шаг профита")
    fee_rate: Decimal = Field(default=Decimal("0.001"), ge=0, le=Decimal("0.1"), description="Комиссия одной стороны сделки, например 0.001 = 0.1%")
    grid_step: Decimal = Field(gt=0, description="Шаг сетки")
    levels_above: int = Field(ge=0, le=100, description="Уровней выше центра")
    levels_below: int = Field(ge=0, le=100, description="Уровней ниже центра")
    rebuild_timeout_sec: int = Field(default=0, ge=0, le=86400)
    # Адаптивные параметры (для strategy adaptive / adaptive_cap)
    adaptive_timer_sec: int = Field(default=15, ge=5, le=3600)
    cashflow_sublot_count: int = Field(default=1, ge=1, le=100)
    cashflow_time_shift_sec: int = Field(default=0, ge=0, le=86400)
    auto_convert_to: str | None = Field(default=None, max_length=10, description="Валюта для авто-конвертации прибыли (например USDC)")


class GridUpdate(BaseModel):
    name: str | None = None
    symbol: str | None = None
    strategy: StrategyType | None = None
    capitalization_enabled: bool | None = None
    capitalization_percent: Decimal | None = Field(default=None, gt=0, le=100)
    capitalization_max_order_quote: Decimal | None = Field(default=None, gt=0)
    lot_size: Decimal | None = None
    lot_quote: Decimal | None = None
    profit_step: Decimal | None = None
    fee_rate: Decimal | None = Field(default=None, ge=0, le=Decimal("0.1"))
    grid_step: Decimal | None = None
    levels_above: int | None = None
    levels_below: int | None = None
    rebuild_timeout_sec: int | None = None
    adaptive_timer_sec: int | None = None
    cashflow_sublot_count: int | None = Field(default=None, ge=1, le=100)
    cashflow_time_shift_sec: int | None = Field(default=None, ge=0, le=86400)
    auto_convert_to: str | None = None


class GridDetailResponse(GridResponse):
    orders: list[GridOrderResponse]


class GridCollectionResponse(BaseModel):
    items: list[GridResponse]


class GridEventsResponse(BaseModel):
    items: list[TradeEventResponse]


class GridOrdersResponse(BaseModel):
    items: list[GridOrderResponse]
