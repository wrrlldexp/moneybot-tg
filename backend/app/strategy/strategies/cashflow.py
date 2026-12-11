from app.models.enums import StrategyType
from app.strategy.strategies.base import StrategyDefinition


class CashflowStrategy(StrategyDefinition):
    """Simple grid execution split into independently scheduled sublots."""

    kind = StrategyType.CASHFLOW
    # Cashflow is based on Simple order pairs, but its sublots continue their
    # own cycles. A full boundary rebuild would require reserving the entire
    # parent lot again after capital has already moved between base and quote.
    boundary_action = "hold"
    accumulation_currency = "quote"
