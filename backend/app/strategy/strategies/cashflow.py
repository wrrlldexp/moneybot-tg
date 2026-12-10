from app.models.enums import StrategyType
from app.strategy.strategies.base import StrategyDefinition


class CashflowStrategy(StrategyDefinition):
    """Simple grid execution split into independently scheduled sublots."""

    kind = StrategyType.CASHFLOW
    boundary_action = "rebuild"
    accumulation_currency = "quote"
