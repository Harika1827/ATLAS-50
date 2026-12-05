"""Portfolio accounting reconciliation utility."""

from decimal import Decimal
from typing import Any

from sqlalchemy.orm import Session

from app.database.models import Asset, MarketPrice, Portfolio


def reconcile_portfolio(
    db: Session,
    portfolio: Portfolio,
    prices_override: dict[str, Decimal] | None = None,
    tolerance: Decimal = Decimal("0.01"),
) -> dict[str, Any]:
    """Verify invariant: Cash + sum(quantity * price) == Total Portfolio Value."""
    prices: dict[str, Decimal] = dict(prices_override or {})
    if not prices:
        for asset in db.query(Asset).all():
            latest = (
                db.query(MarketPrice)
                .filter(MarketPrice.asset_id == asset.id)
                .order_by(MarketPrice.sim_day.desc(), MarketPrice.id.desc())
                .first()
            )
            prices[asset.symbol] = latest.close_price if latest else asset.initial_price

    holdings_value = Decimal("0")
    for h in portfolio.holdings:
        sym = h.asset.symbol if h.asset else ""
        px = prices.get(sym, h.average_cost)
        val = (h.quantity * px).quantize(Decimal("0.000001"))
        holdings_value += val

    computed_total = (portfolio.cash_balance + holdings_value).quantize(Decimal("0.000001"))
    stored_total = portfolio.total_value.quantize(Decimal("0.000001"))
    discrepancy = abs(computed_total - stored_total)
    reconciled = (
        discrepancy <= tolerance
        and portfolio.cash_balance >= Decimal("0")
        and all(h.quantity >= Decimal("0") for h in portfolio.holdings)
    )

    return {
        "client_id": portfolio.client_id,
        "portfolio_id": portfolio.id,
        "cash_balance": portfolio.cash_balance,
        "holdings_value": holdings_value,
        "computed_total": computed_total,
        "stored_total": stored_total,
        "discrepancy": discrepancy,
        "reconciled": reconciled,
    }
