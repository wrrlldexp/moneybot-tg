"""Quote-currency estimate for one Binance isolated-margin round trip."""

from decimal import Decimal


def estimate_cycle_pnl(
    *, amount: Decimal, buy_price: Decimal, sell_price: Decimal,
    buy_fee_rate: Decimal, sell_fee_rate: Decimal,
    base_interest: Decimal, quote_interest: Decimal,
) -> Decimal:
    """Interest inputs are costs allocated to this cycle, in native currencies."""
    values = (amount, buy_price, sell_price, buy_fee_rate, sell_fee_rate,
              base_interest, quote_interest)
    if any(not value.is_finite() or value < 0 for value in values):
        raise ValueError("Expected finite nonnegative margin inputs")
    if min(amount, buy_price, sell_price) == 0:
        raise ValueError("Amount and prices must be positive")
    proceeds = amount * sell_price * (1 - sell_fee_rate)
    cost = amount * buy_price * (1 + buy_fee_rate)
    return proceeds - cost - base_interest * sell_price - quote_interest
