"""Read-only preview scoped to one Binance isolated wallet."""
from datetime import UTC, datetime
from decimal import Decimal

from app.services.grid_service import _params_from_grid
from app.strategy.engine import GridEngine
from app.strategy.executors.ccxt_executor import CcxtExecutor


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
        return {"symbol": grid.symbol, "as_of": datetime.now(UTC), "assets": assets,
                "margin_level": pair["marginLevel"], "center_price": str(center)}
    finally:
        await ex.close()
