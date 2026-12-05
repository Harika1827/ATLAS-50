"""Autonomous portfolio rebalancing logic with drift detection & cooldowns."""

from typing import Any

from app.portfolio.metrics import compute_allocation_drift
from app.portfolio.optimizer import OptimizationResult, optimize_portfolio


def evaluate_rebalance_need(
    current_weights: dict[str, float],
    target_weights: dict[str, float],
    rebalance_threshold: float,
    current_day: int,
    last_rebalanced_day: int,
    cooldown_days: int = 5,
    force: bool = False,
) -> dict[str, Any]:
    """Check whether drift exceeds client threshold and cooldown has elapsed."""
    drift_info = compute_allocation_drift(current_weights, target_weights)
    days_since = current_day - last_rebalanced_day
    in_cooldown = (days_since < cooldown_days) and not force
    exceeds_threshold = drift_info["max_abs_drift"] >= rebalance_threshold

    should_rebalance = (exceeds_threshold or force) and not in_cooldown
    reason = "Rebalance triggered"
    if in_cooldown:
        reason = f"In cooldown period ({days_since}/{cooldown_days} days elapsed)"
    elif not exceeds_threshold and not force:
        reason = (
            f"Max drift {drift_info['max_abs_drift']:.2%} below threshold "
            f"{rebalance_threshold:.2%}"
        )

    return {
        "should_rebalance": should_rebalance,
        "in_cooldown": in_cooldown,
        "exceeds_threshold": exceeds_threshold,
        "drift": drift_info,
        "reason": reason,
    }


def generate_rebalance_proposal(
    symbols: list[str],
    price_history: dict[str, list[float]],
    current_prices: dict[str, float],
    current_holdings_qty: dict[str, float],
    cash_balance: float,
    constraints_cfg: dict[str, Any],
    liquidity_scores: dict[str, float],
    objective: str = "target_rebalance",
    min_trade_notional: float = 250.0,
) -> OptimizationResult:
    """Generate a cost-aware rebalancing proposal via convex optimization."""
    return optimize_portfolio(
        symbols=symbols,
        price_history=price_history,
        current_prices=current_prices,
        current_holdings_qty=current_holdings_qty,
        cash_balance=cash_balance,
        constraints_cfg=constraints_cfg,
        liquidity_scores=liquidity_scores,
        objective=objective,
        min_trade_notional=min_trade_notional,
    )
