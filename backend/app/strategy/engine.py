"""Ядро торговых стратегий — все 6 режимов из legacy MoneyBot v1."""

from __future__ import annotations

import asyncio
import uuid
from datetime import UTC, datetime, timedelta
from decimal import ROUND_DOWN, Decimal

from app.models.enums import OrderSide, OrderStatus, StrategyType
from app.strategy.executor import Executor
from app.strategy.policies import OrderSizingPolicy
from app.strategy.strategies import get_strategy
from app.strategy.types import GridParams, GridState, LiveOrder, Ticker

# Точность для BTC-подобных сумм (8 знаков)
_PREC = Decimal("0.00000001")


def _trunc8(value: Decimal) -> Decimal:
    """Обрезать до 8 знаков (как в legacy: intval(x * 10^8) / 10^8)."""
    return value.quantize(_PREC, rounding=ROUND_DOWN)


class GridEngine:
    """Единый движок для всех стратегий."""

    def __init__(self, params: GridParams, executor: Executor):
        self.params = params
        self.executor = executor

    # ------------------------------------------------------------------
    # Построение начальной сетки
    # ------------------------------------------------------------------

    async def build_initial_grid(self, center_price: Decimal) -> GridState:
        """Раскладывает сетку от min до max с шагом grid_step и маржой profit_step."""
        self._validate_grid_math(center_price)
        if self._is_cashflow:
            return await self._build_cashflow_initial_grid(center_price)
        orders: list[LiveOrder] = []
        idx = 0

        # Получаем баланс один раз, чтобы не ставить ордера на которые нет средств
        balance = await self.executor.get_balance()
        available_base = balance.base
        available_quote = balance.quote

        async def abort_initial_build(reason: str) -> None:
            """Compensate an incomplete initial build before exposing any state.

            An order can be accepted by an exchange while a later level is
            rejected.  Keeping that partial result is unsafe: the next worker
            tick would regard the grid as absent and create a second set.
            """
            cancel_results = await asyncio.gather(
                *(self.executor.cancel_order(order.exchange_order_id) for order in orders),
                return_exceptions=True,
            )
            failed = sum(result is not True for result in cancel_results)
            suffix = f"; не удалось отменить {failed} созданных ордеров" if failed else ""
            raise ValueError(f"Начальная сетка не создана целиком: {reason}{suffix}")

        for level in range(1, self.params.levels_below + 1):
            price_buy = center_price - (self.params.grid_step * Decimal(level))
            price_sell = price_buy + self.params.profit_step
            if price_buy <= 0:
                continue
            lot = self._calc_lot(price_buy)
            cost = _trunc8(lot * price_buy)
            if cost > available_quote:
                await abort_initial_build("недостаточно котировочной валюты для всех BUY-уровней")
            order = await self._place_grid_order(
                OrderSide.BUY, price_buy, price_sell, idx,
            )
            if order is not None:
                orders.append(order)
                available_quote -= cost
            else:
                await abort_initial_build(f"биржа отклонила BUY-уровень {level}")
            idx += 1
        for level in range(1, self.params.levels_above + 1):
            price_sell = center_price + (self.params.grid_step * Decimal(level))
            price_buy = price_sell - self.params.profit_step
            if price_sell <= 0:
                continue
            lot = self._calc_lot(price_sell)
            if lot > available_base:
                await abort_initial_build("недостаточно базовой валюты для всех SELL-уровней")
            order = await self._place_grid_order(
                OrderSide.SELL, price_buy, price_sell, idx,
            )
            if order is not None:
                orders.append(order)
                available_base -= lot
            else:
                await abort_initial_build(f"биржа отклонила SELL-уровень {level}")
            idx += 1
        if not orders:
            raise ValueError(
                "Не удалось разместить ни одного ордера сетки: проверьте доступный "
                "баланс базовой и котировочной валют, минимальный размер ордера и настройки уровней."
            )
        return GridState(center_price=center_price, orders=orders)

    async def _build_cashflow_initial_grid(self, center_price: Decimal) -> GridState:
        """Plan Simple levels as durable, independently scheduled sublots.

        No exchange request is made here.  The worker persists PENDING entries
        first, then ``tick`` releases only due sublots.  Therefore a worker
        restart cannot collapse a time-shifted lot into simultaneous orders.
        """
        count = self.params.cashflow_sublot_count
        if count < 1 or self.params.cashflow_time_shift_sec < 0:
            raise ValueError("Некорректные параметры cashflow sublot")
        balance = await self.executor.get_balance()
        required_quote = Decimal("0")
        required_base = Decimal("0")
        planned: list[tuple[OrderSide, Decimal, Decimal, Decimal]] = []

        for level in range(1, self.params.levels_below + 1):
            buy = center_price - self.params.grid_step * Decimal(level)
            if buy <= 0:
                continue
            amount = self._cashflow_parent_amount(buy)
            required_quote += _trunc8(amount * buy)
            planned.append((OrderSide.BUY, buy, buy + self.params.profit_step, amount))
        for level in range(1, self.params.levels_above + 1):
            sell = center_price + self.params.grid_step * Decimal(level)
            amount = self._cashflow_parent_amount(sell)
            required_base += amount
            planned.append((OrderSide.SELL, sell - self.params.profit_step, sell, amount))

        # The central lot is created only after the first fill.  Startup
        # validates the configured base grid; the later central branch is
        # still protected by the exchange and Cashflow release checks.

        if not planned:
            raise ValueError("У cashflow-сетки нет допустимых уровней")
        if required_quote > balance.quote:
            raise ValueError("Недостаточно котировочной валюты для всех BUY-уровней cashflow")
        if required_base > balance.base:
            raise ValueError("Недостаточно базовой валюты для всех SELL-уровней cashflow")

        now = datetime.now(UTC)
        orders: list[LiveOrder] = []
        index = 0
        for side, buy, sell, total_amount in planned:
            for sublot_index, amount in enumerate(self._split_cashflow_parent(total_amount)):
                orders.append(LiveOrder(
                    id=uuid.uuid4(), side=side, price=buy, price_sell=sell,
                    amount=amount, status=OrderStatus.PENDING, exchange_order_id="",
                    grid_index=index,
                    # Initial Cashflow sublots are placed in parallel within
                    # their parent lot. time_shift starts only after an
                    # individual sublot has actually filled.
                    scheduled_at=now,
                ))
                index += 1
        return GridState(
            center_price=center_price,
            orders=orders,
            cashflow_reference_price=center_price,
            cashflow_central_lot_placed=False,
        )

    def _validate_grid_math(self, center_price: Decimal) -> None:
        if not Decimal("0") < self.params.capitalization_percent <= Decimal("100"):
            raise ValueError("capitalization_percent должен быть в диапазоне 0..100")
        pairs: list[tuple[Decimal, Decimal]] = []
        for level in range(1, self.params.levels_below + 1):
            buy = center_price - self.params.grid_step * Decimal(level)
            if buy > 0:
                pairs.append((buy, buy + self.params.profit_step))
        for level in range(1, self.params.levels_above + 1):
            sell = center_price + self.params.grid_step * Decimal(level)
            buy = sell - self.params.profit_step
            if buy <= 0:
                raise ValueError("profit_step создаёт неположительную цену зеркального BUY")
            pairs.append((buy, sell))
        if not pairs:
            raise ValueError("У сетки нет допустимых ценовых уровней")
        unprofitable = [
            (buy, sell)
            for buy, sell in pairs
            if self.params.profit_step <= self.params.fee * (buy + sell)
        ]
        if unprofitable:
            raise ValueError(
                "profit_step не покрывает комиссию полного цикла на всех уровнях сетки"
            )

    def _calc_lot(self, price: Decimal) -> Decimal:
        """Рассчитать размер лота. Если lot_quote задан — пересчёт по цене."""
        if self.params.lot_quote and price > 0:
            return _trunc8(self.params.lot_quote / price)
        return self.params.lot_size

    async def _place_grid_order(
        self,
        side: OrderSide,
        price_buy: Decimal,
        price_sell: Decimal,
        grid_index: int,
        amount: Decimal | None = None,
    ) -> LiveOrder | None:
        """Размещает ордер на бирже. Возвращает None если биржа отклонила."""
        price = price_buy if side == OrderSide.BUY else price_sell
        lot = amount if amount is not None else self._calc_lot(price)
        # Throttle: пауза перед запросом к бирже, чтобы не превышать rate limit
        await asyncio.sleep(0.15)
        result = await self.executor.place_order(side, price, lot)
        if not result.success:
            return None
        actual_price = result.price if result.price is not None else price
        actual_amount = result.amount if result.amount is not None else lot
        if side == OrderSide.BUY:
            pair_buy = actual_price
            pair_sell = actual_price + self.params.profit_step
        else:
            pair_sell = actual_price
            pair_buy = actual_price - self.params.profit_step
        return LiveOrder(
            id=uuid.uuid4(),
            side=side,
            price=pair_buy,
            price_sell=pair_sell,
            amount=actual_amount,
            status=OrderStatus.PLACED,
            exchange_order_id=result.exchange_order_id,
            grid_index=grid_index,
        )

    # ------------------------------------------------------------------
    # Свойства стратегии
    # ------------------------------------------------------------------

    @property
    def _is_adaptive(self) -> bool:
        return get_strategy(self.params.strategy).boundary_action == "shift"

    @property
    def _is_cashflow(self) -> bool:
        return self.params.strategy == StrategyType.CASHFLOW

    async def _release_due_cashflow_sublots(self, state: GridState, now: datetime) -> None:
        """Place only persisted sublots whose time shift has elapsed."""
        due = [
            order for order in state.orders
            if order.status == OrderStatus.PENDING
            and order.scheduled_at is not None and order.scheduled_at <= now
        ]
        placed_now: list[LiveOrder] = []
        for pending in due:
            placed = await self._place_grid_order(
                pending.side, pending.price, pending.price_sell,
                pending.grid_index, pending.amount,
            )
            if placed is None:
                # A rejected branch does not own the other branches' capital.
                # Keep it isolated and retry after its personal interval.
                pending.scheduled_at = now + timedelta(seconds=self.params.cashflow_time_shift_sec)
                continue
            pending.status = placed.status
            pending.exchange_order_id = placed.exchange_order_id
            pending.price = placed.price
            pending.price_sell = placed.price_sell
            pending.amount = placed.amount
            placed_now.append(pending)

    @property
    def _is_capitalization(self) -> bool:
        return self.params.capitalization_enabled

    @property
    def _is_reverse(self) -> bool:
        return get_strategy(self.params.strategy).accumulation_currency == "base"

    # ------------------------------------------------------------------
    # Обработка исполнения ордера (on_order_filled) — ядро legacy orderCheck
    # ------------------------------------------------------------------

    async def on_order_filled(
        self,
        state: GridState,
        filled_order: LiveOrder,
        filled_amount: Decimal | None = None,
    ) -> GridState:
        """Обрабатывает исполненный ордер в зависимости от стратегии."""
        # Помечаем ордер как filled
        for order in state.orders:
            if order.exchange_order_id == filled_order.exchange_order_id:
                order.status = OrderStatus.FILLED
                order.filled_at = filled_order.filled_at
                break

        central_created = False
        if self._is_cashflow and not state.cashflow_central_lot_placed:
            await self._schedule_cashflow_central_lot(state, filled_order)
            central_created = True

        order_amount = filled_amount if filled_amount is not None else filled_order.amount
        strategy = self.params.strategy

        if filled_order.side == OrderSide.BUY:
            # Купили → продаём
            if central_created and filled_order.price_sell == (state.cashflow_reference_price or state.center_price):
                return state
            state = await self._handle_buy_filled(state, filled_order, order_amount, strategy)
        else:
            # Продали → покупаем
            if central_created and filled_order.price == (state.cashflow_reference_price or state.center_price):
                return state
            state = await self._handle_sell_filled(state, filled_order, order_amount, strategy)

        return state

    async def _schedule_cashflow_central_lot(self, state: GridState, filled_order: LiveOrder) -> None:
        """Schedule the one central parent lot required by Cashflow.

        A base grid has a two-step gap around its reference price.  The first
        fill tells us which way the reference moved: a lower BUY creates a
        central SELL, an upper SELL creates a central BUY.  The parent lot is
        split into normal sublots and each gets a fixed independent deadline.
        """
        reference = state.cashflow_reference_price or state.center_price
        central_side = OrderSide.SELL if filled_order.side == OrderSide.BUY else OrderSide.BUY
        base_time = filled_order.filled_at or datetime.now(UTC)
        # Central is a replacement of the nearest opposite boundary parent,
        # not a 21st parent that needs extra capital.
        candidates = [o for o in state.orders if o.side == central_side and o.status in (OrderStatus.PENDING, OrderStatus.PLACED)]
        if central_side == OrderSide.SELL:
            boundary = min((o.price_sell for o in candidates if o.price_sell > reference), default=None)
            price_buy, price_sell = reference - self.params.profit_step, reference
            selected = [o for o in candidates if o.price_sell == boundary]
        else:
            boundary = max((o.price for o in candidates if o.price < reference), default=None)
            price_buy, price_sell = reference, reference + self.params.profit_step
            selected = [o for o in candidates if o.price == boundary]
        if len(selected) != self.params.cashflow_sublot_count:
            raise ValueError("Не найдена полная граничная ветка для central Cashflow lot")
        for order in selected:
            if order.status == OrderStatus.PLACED:
                await self.executor.cancel_order(order.exchange_order_id)
            order.side = central_side
            order.price = price_buy
            order.price_sell = price_sell
            order.status = OrderStatus.PENDING
            order.exchange_order_id = ""
            # Central is one parent lot: its independent sublots are released
            # in parallel after the same personal delay from the first fill.
            order.scheduled_at = base_time + timedelta(seconds=self.params.cashflow_time_shift_sec)
        state.cashflow_central_lot_placed = True

    def _cashflow_parent_amount(self, price: Decimal) -> Decimal:
        """Return the actual parent amount after equal valid sublot sizing."""
        amount = sum(self._split_cashflow_parent(self._calc_lot(price)), start=Decimal("0"))
        if amount <= 0:
            raise ValueError("Размер cashflow lot после округления биржей стал нулевым")
        return amount

    def _split_cashflow_parent(self, total_amount: Decimal) -> list[Decimal]:
        """Split a normalized parent lot without silently losing its remainder.

        The exchange accepts only multiples of its quantity step.  Normalizing
        *after* a naive division can make every sublot smaller (24 -> four
        5s), silently changing a parent lot into 20.  Normalize the parent
        first, then put the valid remainder into the last independent branch.
        """
        count = self.params.cashflow_sublot_count
        # Cashflow branches are fixed and independent: a parent must never
        # degrade into 5/5/5/8 merely because the venue truncates quantity.
        # Round each branch upward to the nearest valid quantity step, then
        # reserve the resulting real parent amount before anything is placed.
        part = self.executor.normalize_amount_up(total_amount / Decimal(count))
        if part <= 0:
            raise ValueError("Размер cashflow sublot после округления биржей стал нулевым")
        return [part] * count

    async def _handle_buy_filled(
        self,
        state: GridState,
        order: LiveOrder,
        order_amount: Decimal,
        strategy: StrategyType,
    ) -> GridState:
        """Купили → ставим ордер на продажу (или перекупку для адаптивных)."""
        # Любая стратегия обязана закрывать весь фактически купленный объём.
        # lot_quote применяется только к новому BUY, но не пересчитывает SELL.
        new_order = await self._next_order_after_fill(
            order, OrderSide.SELL, order.price_sell, order_amount,
        )
        if new_order is not None:
            state.orders.append(new_order)

        return state

    async def _handle_sell_filled(
        self,
        state: GridState,
        order: LiveOrder,
        order_amount: Decimal,
        strategy: StrategyType,
    ) -> GridState:
        """Продали → ставим ордер на покупку."""
        net_quote, net_base = self._calc_profit(order, order_amount)

        # Факт завершённого SELL и его PnL фиксируется независимо от того,
        # удастся ли разместить следующий BUY.
        state.total_trades += 1
        state.realized_pnl += net_quote
        if strategy == StrategyType.REVERSE:
            state.realized_base_pnl += net_base

        # Cashflow is made of fixed, independent sublots.  A completed
        # sublot restarts with its own executed amount — never with the full
        # parent lot_quote.  Capitalization, when explicitly enabled, is the
        # only allowed source of a different next amount.
        base_amount = order_amount if self._is_cashflow else self._calc_lot(order.price)
        sizing = OrderSizingPolicy.next_buy_amount(
            strategy=strategy,
            base_amount=base_amount,
            completed_amount=order_amount,
            net_quote_profit=net_quote,
            net_base_profit=net_base,
            buy_price=order.price,
            capitalization_enabled=self.params.capitalization_enabled,
            capitalization_percent=self.params.capitalization_percent,
            max_order_quote=self.params.capitalization_max_order_quote,
        )
        new_order = await self._next_order_after_fill(
            order, OrderSide.BUY, order.price, sizing.amount,
        )
        if new_order is not None:
            strategy_profit = net_base if strategy == StrategyType.REVERSE else net_quote
            new_order.profit = order.profit + strategy_profit
            new_order.count_complete = order.count_complete + 1
            state.orders.append(new_order)

        return state

    async def _next_order_after_fill(
        self,
        source: LiveOrder,
        new_side: OrderSide,
        price: Decimal,
        amount: Decimal,
    ) -> LiveOrder | None:
        """Create the next order without mixing Cashflow sublot lifecycles.

        Simple/Adaptive/Reverse retain the immediate mirror placement.  Each
        Cashflow branch instead waits for *its own* configured timer after a
        fill.  There is deliberately no shared queue: simultaneous fills may
        become simultaneously due, while unrelated branches never block one
        another.
        """
        if not self._is_cashflow:
            return await self._flip_order(source, new_side, price, amount)

        filled_at = source.filled_at or datetime.now(UTC)
        if new_side == OrderSide.BUY:
            pair_buy = price
            pair_sell = price + self.params.profit_step
        else:
            pair_sell = price
            pair_buy = price - self.params.profit_step
        return LiveOrder(
            id=uuid.uuid4(),
            side=new_side,
            price=pair_buy,
            price_sell=pair_sell,
            amount=amount,
            status=OrderStatus.PENDING,
            exchange_order_id="",
            # grid_index is the durable identity of a Cashflow sublot branch.
            grid_index=source.grid_index,
            scheduled_at=filled_at + timedelta(seconds=self.params.cashflow_time_shift_sec),
        )

    def _calc_profit(self, order: LiveOrder, order_amount: Decimal) -> tuple[Decimal, Decimal]:
        """Вернуть чистую прибыль одновременно в quote и base.

        Формула: g_net = trunc(q * profit_step - fee * q * (p_buy + p_sell))
        Для reverse: g_net_base = trunc(g_net_quote / p_buy)
        """
        fee = self.params.fee
        # Чистая прибыль в quote (USDT)
        gross_quote = order_amount * self.params.profit_step
        fee_cost = fee * order_amount * (order.price + order.price_sell)
        net_quote = _trunc8(gross_quote - fee_cost)
        # Убыток нельзя превращать в ноль: бухгалтерия обязана отражать
        # фактический результат, а политика размера просто не реинвестирует его.
        return net_quote, _trunc8(net_quote / order.price)

    async def _flip_order(
        self,
        source: LiveOrder,
        new_side: OrderSide,
        price: Decimal,
        amount: Decimal,
    ) -> LiveOrder | None:
        """Создаёт зеркальный ордер. Возвращает None если биржа отклонила."""
        result = await self.executor.place_order(new_side, price, amount)
        if not result.success:
            return None
        actual_price = result.price if result.price is not None else price
        actual_amount = result.amount if result.amount is not None else amount
        if new_side == OrderSide.BUY:
            pair_buy = actual_price
            pair_sell = actual_price + self.params.profit_step
        else:
            pair_sell = actual_price
            pair_buy = actual_price - self.params.profit_step
        return LiveOrder(
            id=uuid.uuid4(),
            side=new_side,
            price=pair_buy,
            price_sell=pair_sell,
            amount=actual_amount,
            status=OrderStatus.PLACED,
            exchange_order_id=result.exchange_order_id,
            grid_index=source.grid_index,
        )

    # ------------------------------------------------------------------
    # Адаптивная подсетка — сдвиг (из legacy adaptive.php)
    # ------------------------------------------------------------------

    # ------------------------------------------------------------------
    # Адаптивный сдвиг — двигает ВСЮ сетку на дельту
    # ------------------------------------------------------------------

    async def shift_grid(
        self,
        state: GridState,
        current_price: Decimal,
        now: datetime | None = None,
    ) -> GridState:
        """Сдвигает всю сетку на дельту между текущей ценой и крайним ордером.

        Цена выше сетки → delta = цена - max(price_sell) → прибавляем ко всем
        Цена ниже сетки → delta = min(price) - цена → вычитаем из всех
        """
        placed = [o for o in state.orders if o.status == OrderStatus.PLACED]
        if not placed:
            return state

        max_sell = max(o.price_sell for o in placed)
        min_buy = min(o.price for o in placed)

        if current_price > max_sell:
            delta = current_price - max_sell
        elif current_price < min_buy:
            delta = -(min_buy - current_price)
        else:
            return state  # цена внутри сетки

        # Отменяем все placed ордера на бирже
        for order in placed:
            await asyncio.sleep(0.15)
            await self.executor.cancel_order(order.exchange_order_id)
            order.status = OrderStatus.CANCELLED

        # Ставим новые ордера со сдвинутыми ценами
        new_orders: list[LiveOrder] = []
        for order in placed:
            new_price = order.price + delta
            new_price_sell = order.price_sell + delta
            if new_price <= 0:
                continue
            lot = self._calc_lot(new_price)
            side = OrderSide.BUY if new_price < current_price else OrderSide.SELL
            new_order = await self._place_grid_order(
                side, new_price, new_price_sell, order.grid_index, lot,
            )
            if new_order is not None:
                new_orders.append(new_order)
            else:
                # После отмены старой подсетки нельзя оставлять её частично
                # восстановленной: это меняет математику adaptive-стратегии.
                cancel_results = await asyncio.gather(
                    *(self.executor.cancel_order(item.exchange_order_id) for item in new_orders),
                    return_exceptions=True,
                )
                failed = sum(result is not True for result in cancel_results)
                suffix = f"; не удалось отменить {failed} новых ордеров" if failed else ""
                raise ValueError(
                    "Адаптивный сдвиг не создан целиком: биржа отклонила уровень"
                    f"{suffix}"
                )

        state.orders.extend(new_orders)
        state.last_boundary_hit_at = None
        state.last_adaptive_at = now or datetime.now(UTC)
        return state

    # ------------------------------------------------------------------
    # Boundary & Rebuild
    # ------------------------------------------------------------------

    def check_boundary(self, state: GridState, current_price: Decimal, now: datetime) -> GridState:
        active_orders = [o for o in state.orders if o.status == OrderStatus.PLACED]
        if not active_orders:
            return state

        min_price = min(o.price for o in active_orders)
        max_price = max(o.price_sell for o in active_orders)
        outside = current_price < min_price or current_price > max_price

        if outside and state.last_boundary_hit_at is None:
            state.last_boundary_hit_at = now
        elif not outside and state.last_boundary_hit_at is not None:
            state.last_boundary_hit_at = None
        return state

    def should_rebuild(self, state: GridState, now: datetime) -> bool:
        if state.last_boundary_hit_at is None:
            return False
        return now - state.last_boundary_hit_at >= timedelta(seconds=self.params.rebuild_timeout_sec)

    async def rebuild_grid(self, state: GridState, new_center_price: Decimal) -> GridState:
        for order in state.orders:
            if order.status == OrderStatus.PLACED:
                await asyncio.sleep(0.15)
                await self.executor.cancel_order(order.exchange_order_id)
                order.status = OrderStatus.CANCELLED
            elif order.status == OrderStatus.PENDING:
                order.status = OrderStatus.CANCELLED

        new_state = await self.build_initial_grid(new_center_price)
        new_state.realized_pnl = state.realized_pnl
        new_state.realized_base_pnl = state.realized_base_pnl
        new_state.total_trades = state.total_trades
        new_state.last_boundary_hit_at = None
        return new_state

    # ------------------------------------------------------------------
    # Главный tick
    # ------------------------------------------------------------------

    async def tick(self, state: GridState, now: datetime) -> GridState:
        if self._is_cashflow:
            await self._release_due_cashflow_sublots(state, now)
        ticker = await self.executor.get_ticker()

        # Защита от некорректного тикера (bid/ask = 0 или спред > 5%)
        if ticker.bid <= 0 or ticker.ask <= 0:
            return state
        spread_pct = (ticker.ask - ticker.bid) / ticker.mid * Decimal("100")
        if spread_pct > Decimal("5"):
            return state  # Аномальный спред — пропускаем тик

        # Проверка fills — on_order_filled сам ставит зеркальный ордер (flip)
        placed_orders = [o for o in state.orders if o.status == OrderStatus.PLACED]
        placed_ids = [o.exchange_order_id for o in placed_orders]
        if placed_ids:
            # Один вызов get_open_orders для определения пропавших ордеров
            open_orders = await self.executor.get_open_orders()
            if open_orders is None:
                # Ошибка запроса — пропускаем тик, не трогаем ордера
                return state
            open_ids = {o["id"] for o in open_orders}
            missing_orders = [o for o in placed_orders if o.exchange_order_id not in open_ids]

            for order in missing_orders:
                # Верифицируем статус каждого пропавшего ордера через API биржи.
                # Это защита от ложных fills при рестарте: отменённый ордер тоже
                # отсутствует в open orders, но его не нужно "флипать".
                actual_status = await self.executor.get_order_status(order.exchange_order_id)
                if actual_status == OrderStatus.FILLED:
                    order.status = OrderStatus.FILLED
                    order.filled_at = now
                    state = await self.on_order_filled(state, order)
                elif actual_status == OrderStatus.CANCELLED:
                    order.status = OrderStatus.CANCELLED
                # ERROR — не трогаем, попробуем в следующем тике

        # Boundary check
        state = self.check_boundary(state, ticker.mid, now)
        if self.should_rebuild(state, now):
            if self._is_adaptive:
                # Адаптивная: сдвигаем всю сетку на дельту
                cooldown_ready = (
                    state.last_adaptive_at is None
                    or now - state.last_adaptive_at
                    >= timedelta(seconds=self.params.adaptive_timer_sec)
                )
                if cooldown_ready:
                    state = await self.shift_grid(state, ticker.mid, now)
            elif not self._is_cashflow:
                # Простые стратегии: полная перестройка
                state = await self.rebuild_grid(state, ticker.mid)

        return state
