"""Read-only preview scoped to one Binance isolated wallet."""
from datetime import UTC, datetime
from decimal import Decimal

from app.services.grid_service import _params_from_grid
from app.strategy.engine import GridEngine
from app.strategy.executors.ccxt_executor import CcxtExecutor


def wallet_start_conflicts(pair: dict, orders: list) -> list[str]:
    """Check a fresh start. Existing liabilities cannot be attributed to a new grid."""
    if not isinstance(orders, list):
        raise ValueError("Нет подтверждённого списка маржинальных ордеров")
    conflicts = []
    if orders:
        conflicts.append(f"Открытых ордеров на isolated-счёте пары: {len(orders)}")
    for key in ("baseAsset", "quoteAsset"):
        asset = pair[key]
        for field in ("borrowed", "interest"):
            value = Decimal(asset[field])
            if not value.is_finite() or value < 0:
                raise ValueError("Некорректная сумма обязательств isolated-счёта")
            if value > 0:
                label = "Долг" if field == "borrowed" else "Проценты"
                conflicts.append(f"{label}: {value} {asset['asset']}")
    return conflicts


async def preview_isolated_grid(grid) -> dict:
    account = grid.account
    if grid.market_mode != "isolated_margin" or account.exchange.lower() != "binance" or account.is_testnet:
        raise ValueError("Для просмотра требуется аккаунт Binance Isolated Margin")
    ex = CcxtExecutor("binance", account.decrypt_api_key(), account.decrypt_api_secret(),
                      symbol=grid.symbol, testnet=False)
    try:
        await ex.exchange.load_markets()
        market = ex.exchange.market(grid.symbol)
        wallet = await ex.exchange.sapi_get_margin_isolated_account({"symbols": market["id"]})
        pair = next((p for p in wallet["assets"] if p["symbol"] == market["id"]), None)
        if not pair:
            raise ValueError("Изолированный кошелёк этой пары не открыт")
        orders = await ex.exchange.sapi_get_margin_openorders({"symbol": market["id"], "isIsolated": "TRUE"})
        conflicts = wallet_start_conflicts(pair, orders)
        ticker = await ex.get_ticker()
        if ticker.bid <= 0 or ticker.ask < ticker.bid:
            raise ValueError("Недоступна актуальная котировка")
        engine = GridEngine(_params_from_grid(grid), ex)
        center = ticker.mid
        engine._validate_grid_math(center)
        assets = []
        for buy, key, levels in [(True, "quoteAsset", grid.levels_below), (False, "baseAsset", grid.levels_above)]:
            asset = pair[key]
            required = Decimal(0)
            for i in range(1, levels + 1):
                price = center + grid.grid_step * i * (-1 if buy else 1)
                if price <= 0:
                    continue
                amount = (engine._cashflow_parent_amount(price) if engine._is_cashflow
                          else ex.normalize_amount(engine._calc_lot(price)))
                required += amount * price if buy else amount
            assets.append({**{k: asset[k] for k in ("asset", "free", "locked", "borrowed", "interest")},
                           "required": str(required), "shortfall": str(max(Decimal(0), required - Decimal(asset["free"])))})
        if grid.margin_auto_borrow:
            if not grid.margin_interest_hours:
                raise ValueError("Укажите горизонт оценки процентов для этой сетки")
            rates = await ex.exchange.sapi_get_margin_next_hourly_interest_rate({
                "assets": ",".join(a["asset"] for a in assets), "isIsolated": "TRUE",
            })
            hourly = {r["asset"]: Decimal(r["nextHourlyInterestRate"]) for r in rates}
            for asset in assets:
                rate = hourly.get(asset["asset"])
                if rate is None or not rate.is_finite() or rate < 0:
                    raise ValueError("Нет подтверждённой ставки займа для актива")
                asset["estimated_interest"] = str(Decimal(asset["shortfall"]) * rate * grid.margin_interest_hours)
        return {"symbol": grid.symbol, "as_of": datetime.now(UTC), "assets": assets,
                "wallet_start_conflicts": conflicts,
                "interest_hours": grid.margin_interest_hours,
                "margin_level": pair["marginLevel"], "center_price": str(center)}
    finally:
        await ex.close()
