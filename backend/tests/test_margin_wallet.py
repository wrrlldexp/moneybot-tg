import pytest

from app.services.margin_preview import wallet_start_conflicts


def test_new_grid_detects_debt_interest_and_open_orders():
    pair = {key: {"asset": asset, "borrowed": "0", "interest": "0"}
            for key, asset in (("baseAsset", "USDC"), ("quoteAsset", "USDT"))}
    assert wallet_start_conflicts(pair, []) == []
    pair["baseAsset"]["interest"] = "0.00001"
    pair["quoteAsset"]["borrowed"] = "12"
    assert len(wallet_start_conflicts(pair, [{"orderId": 1}])) == 3
    with pytest.raises(ValueError):
        wallet_start_conflicts(pair, None)
