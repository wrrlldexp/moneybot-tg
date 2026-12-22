from uuid import uuid4

import pytest
from pydantic import ValidationError

from app.schemas.grid import GridCreate


def settings(**overrides):
    return GridCreate(**dict(dict(account_id=uuid4(), name="test", lot_size=1,
                                  levels_above=1, levels_below=1, grid_step=1,
                                  profit_step=1), **overrides))


def test_spot_default_and_separate_margin_limits():
    assert settings().market_mode == "spot"
    with pytest.raises(ValidationError):
        settings(margin_auto_borrow=True, margin_min_level=2, margin_max_debt_quote=10)
    for missing in ("margin_min_level", "margin_max_debt_quote", "margin_interest_hours"):
        limits = dict(margin_min_level=2, margin_max_debt_quote=10, margin_interest_hours=6)
        del limits[missing]
        with pytest.raises(ValidationError):
            settings(market_mode="isolated_margin", margin_auto_borrow=True, **limits)
    assert settings(market_mode="isolated_margin", margin_auto_borrow=True,
                    margin_min_level=2, margin_max_debt_quote=10, margin_interest_hours=6).margin_auto_borrow
