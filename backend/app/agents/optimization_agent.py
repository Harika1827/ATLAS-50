"""Agent 2: Portfolio Optimization Agent (strictly client-scoped)."""

from datetime import datetime, timedelta, timezone
from decimal import Decimal
from typing import Any
import uuid

from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.database.models import OptimizationProposal
from app.portfolio.metrics import compute_allocation_drift, compute_portfolio_weights
from app.portfolio.optimizer import OptimizationResult, optimize_portfolio


class PortfolioOptimizationAgent:
    """Agent 2: Generates CVXPY-backed optimization proposals for a single client."""

    name = "PORTFOLIO_OPTIMIZATION_AGENT"

    def propose(
        self,
        db: Session,
        *,
        client_id: int,
        portfolio_cash: Decimal,
        holdings_qty: dict[str, Decimal],
        constraints_cfg: dict[str, Any],
        price_history: dict[str, list[float]],
        current_prices: dict[str, Decimal],
        liquidity_scores: dict[str, float],
        objective: str = "risk_constrained",
        risk_aversion: float = 2.5,
        run_id: str | None = None,
    ) -> tuple[OptimizationResult, OptimizationProposal | None, dict[str, Any]]:
        symbols = sorted(current_prices.keys())
        prices_float = {s: float(px) for s, px in current_prices.items()}
        holdings_float = {s: float(holdings_qty.get(s, Decimal("0"))) for s in symbols}

        _, cur_weights, _ = compute_portfolio_weights(holdings_qty, current_prices, portfolio_cash)
        target_weights = constraints_cfg.get("target_weights", {})
        drift_info = compute_allocation_drift(cur_weights, target_weights)

        res = optimize_portfolio(
            symbols=symbols,
            price_history=price_history,
            current_prices=prices_float,
            current_holdings_qty=holdings_float,
            cash_balance=float(portfolio_cash),
            constraints_cfg=constraints_cfg,
            liquidity_scores=liquidity_scores,
            objective=objective,
            risk_aversion=risk_aversion,
            min_trade_notional=get_settings().min_trade_notional,
        )

        settings = get_settings()
        proposal_id = f"PROP-{uuid.uuid4().hex[:12].upper()}"
        expires_at = datetime.now(timezone.utc) + timedelta(minutes=settings.proposal_ttl_minutes)

        # Controlled failure: failed optimization NEVER generates an executable proposal
        status = "DRAFT" if res.success else "FAILED"
        trades = res.proposed_trades if res.success else []

        proposal = OptimizationProposal(
            proposal_id=proposal_id,
            client_id=client_id,
            run_id=run_id,
            objective=res.objective,
            solver_status=res.solver_status,
            current_weights=res.current_weights,
            proposed_weights=res.proposed_weights,
            proposed_trades=trades,
            expected_return=Decimal(str(round(res.expected_return, 6))),
            expected_volatility=Decimal(str(round(res.expected_volatility, 6))),
            estimated_tx_cost=Decimal(str(round(res.estimated_tx_cost, 6))),
            explanation=res.explanation,
            status=status,
            idempotency_key=f"PROP-IDEM-{uuid.uuid4().hex[:16]}",
            expires_at=expires_at,
        )
        db.add(proposal)
        db.flush()

        return res, proposal, drift_info
