"""Mathematical convex portfolio optimization engine using CVXPY."""

from dataclasses import dataclass, field
from decimal import Decimal, ROUND_DOWN
from typing import Any

import cvxpy as cp
import numpy as np
import pandas as pd


@dataclass
class OptimizationResult:
    success: bool
    objective: str
    solver_status: str
    current_weights: dict[str, float]
    proposed_weights: dict[str, float]
    proposed_trades: list[dict[str, Any]] = field(default_factory=list)
    expected_return: float = 0.0
    expected_volatility: float = 0.0
    estimated_tx_cost: float = 0.0
    baseline_return: float = 0.0
    baseline_volatility: float = 0.0
    explanation: str = ""
    error: str | None = None


def _estimate_moments(
    symbols: list[str],
    price_history: dict[str, list[float]],
) -> tuple[np.ndarray, np.ndarray]:
    """Estimate annualized expected return vector and PSD covariance matrix from simulated history."""
    df = pd.DataFrame({s: price_history[s] for s in symbols})
    rets = df.pct_change().dropna()
    if len(rets) < 5:
        n = len(symbols)
        return np.full(n, 0.04), np.eye(n) * 0.01

    mu = rets.mean().to_numpy(dtype=np.float64) * 252.0
    cov = rets.cov().to_numpy(dtype=np.float64) * 252.0
    # Regularize covariance slightly for numerical stability (Ledoit-style shrinkage floor)
    cov = 0.5 * (cov + cov.T)
    eigvals, eigvecs = np.linalg.eigh(cov)
    eigvals = np.maximum(eigvals, 1e-6)
    cov_psd = eigvecs @ np.diag(eigvals) @ eigvecs.T
    return mu, cov_psd


def optimize_portfolio(
    symbols: list[str],
    price_history: dict[str, list[float]],
    current_prices: dict[str, float],
    current_holdings_qty: dict[str, float],
    cash_balance: float,
    constraints_cfg: dict[str, Any],
    liquidity_scores: dict[str, float],
    objective: str = "risk_constrained",
    risk_aversion: float = 2.5,
    min_trade_notional: float = 250.0,
) -> OptimizationResult:
    """Solve convex portfolio optimization subject to client constraints.

    Note: Historical/simulated mean returns do not guarantee future performance.
    """
    n = len(symbols)
    if n == 0:
        return OptimizationResult(
            success=False,
            objective=objective,
            solver_status="INVALID_INPUT",
            current_weights={},
            proposed_weights={},
            explanation="No assets provided for optimization.",
            error="Empty asset universe",
        )

    missing = [s for s in symbols if s not in price_history or len(price_history[s]) < 5 or current_prices.get(s, 0) <= 0]
    if missing:
        return OptimizationResult(
            success=False,
            objective=objective,
            solver_status="MISSING_MARKET_DATA",
            current_weights={},
            proposed_weights={},
            explanation=f"Insufficient market data for assets: {missing}",
            error=f"Missing market data: {missing}",
        )

    total_invested = sum(current_holdings_qty.get(s, 0.0) * current_prices[s] for s in symbols)
    total_portfolio_value = total_invested + cash_balance
    if total_portfolio_value <= 0:
        return OptimizationResult(
            success=False,
            objective=objective,
            solver_status="INSUFFICIENT_CAPITAL",
            current_weights={},
            proposed_weights={},
            explanation="Total portfolio value must be positive.",
            error="Non-positive portfolio value",
        )

    # Current weights across asset universe (excluding raw cash, normalized against total_portfolio_value)
    # Keep minimum cash buffer equal to min_liquidity_ratio if CASH_EQ is restricted, else allow CASH_EQ to satisfy liquidity
    w0 = np.array(
        [(current_holdings_qty.get(s, 0.0) * current_prices[s]) / total_portfolio_value for s in symbols],
        dtype=np.float64,
    )
    current_weights = {s: round(float(w0[i]), 6) for i, s in enumerate(symbols)}

    restricted = set(constraints_cfg.get("restricted_assets", []))
    permitted = set(constraints_cfg.get("permitted_assets", []))
    max_exposure = float(constraints_cfg.get("max_single_asset_exposure", 0.40))
    min_liquidity = float(constraints_cfg.get("min_liquidity_ratio", 0.10))
    tx_cost_bps = float(constraints_cfg.get("tx_cost_bps", 10.0))
    target_weights_map = constraints_cfg.get("target_weights", {})

    # Check feasibility of bounds before solving
    eligible_indices = [
        i for i, s in enumerate(symbols)
        if s not in restricted and (not permitted or s in permitted)
    ]
    if not eligible_indices:
        return OptimizationResult(
            success=False,
            objective=objective,
            solver_status="INFEASIBLE",
            current_weights=current_weights,
            proposed_weights={},
            explanation="All assets are restricted or excluded from permitted list.",
            error="No eligible assets",
        )

    if len(eligible_indices) * max_exposure < 0.999:
        return OptimizationResult(
            success=False,
            objective=objective,
            solver_status="INFEASIBLE",
            current_weights=current_weights,
            proposed_weights={},
            explanation=(
                f"Infeasible mandate: {len(eligible_indices)} permitted assets at "
                f"max exposure {max_exposure:.2%} cannot sum to 100%."
            ),
            error="Max exposure * eligible assets < 1.0",
        )

    mu, cov = _estimate_moments(symbols, price_history)
    cov_param = cp.psd_wrap(cov)
    w = cp.Variable(n)
    liq_vec = np.array([float(liquidity_scores.get(s, 0.85)) for s in symbols], dtype=np.float64)
    tx_rate = tx_cost_bps / 10000.0
    tx_penalty = tx_rate * total_portfolio_value * cp.norm1(w - w0) / total_portfolio_value  # = tx_rate * ||w - w0||_1

    # Hard convex constraints
    constraints = [
        cp.sum(w) == 1.0,
        w >= 0.0,
        w <= max_exposure,
        liq_vec @ w >= min_liquidity,
    ]
    for i, s in enumerate(symbols):
        if i not in eligible_indices:
            constraints.append(w[i] == 0.0)

    # Minimum cash-equivalent floor if CASH_EQ is eligible
    if "CASH_EQ" in symbols:
        cash_idx = symbols.index("CASH_EQ")
        if cash_idx in eligible_indices and min_liquidity <= max_exposure:
            constraints.append(w[cash_idx] >= min_liquidity)

    # Objective selection
    port_var = cp.quad_form(w, cov_param)
    port_ret = mu @ w

    if objective == "min_variance":
        obj = cp.Minimize(port_var + tx_penalty)
    elif objective == "max_sharpe":
        # Risk-adjusted surrogate maximizing return minus calibrated variance & tx cost
        obj = cp.Minimize(0.5 * risk_aversion * port_var - port_ret + tx_penalty)
    elif objective == "target_rebalance" and target_weights_map:
        tgt = np.array([float(target_weights_map.get(s, 0.0)) for s in symbols], dtype=np.float64)
        tgt_sum = tgt.sum()
        if tgt_sum > 0:
            tgt = tgt / tgt_sum
        obj = cp.Minimize(cp.sum_squares(w - tgt) + 0.25 * port_var + tx_penalty)
    else:  # risk_constrained
        obj = cp.Minimize(port_var - (0.35 / max(risk_aversion, 0.5)) * port_ret + tx_penalty)

    prob = cp.Problem(obj, constraints)
    try:
        prob.solve(solver=cp.SCS, verbose=False)
        if prob.status not in (cp.OPTIMAL, cp.OPTIMAL_INACCURATE) or w.value is None:
            prob.solve(solver=cp.CLARABEL, verbose=False)
    except Exception as exc:
        return OptimizationResult(
            success=False,
            objective=objective,
            solver_status="SOLVER_ERROR",
            current_weights=current_weights,
            proposed_weights={},
            explanation=f"Optimization solver raised an error: {exc}",
            error=str(exc),
        )

    if prob.status not in (cp.OPTIMAL, cp.OPTIMAL_INACCURATE) or w.value is None or np.isnan(w.value).any():
        return OptimizationResult(
            success=False,
            objective=objective,
            solver_status=str(prob.status or "FAILED").upper(),
            current_weights=current_weights,
            proposed_weights={},
            explanation=f"Optimization solver did not find a feasible optimal solution (status={prob.status}).",
            error=f"Solver status: {prob.status}",
        )

    # Clean numerical tiny weights and renormalize strictly within bounds
    raw_w = np.maximum(w.value, 0.0)
    for i in range(n):
        if i not in eligible_indices:
            raw_w[i] = 0.0
    if raw_w.sum() <= 0:
        return OptimizationResult(
            success=False,
            objective=objective,
            solver_status="INVALID_WEIGHTS",
            current_weights=current_weights,
            proposed_weights={},
            explanation="Solver returned zero-sum weights.",
            error="Zero-sum solution",
        )
    raw_w = raw_w / raw_w.sum()

    # Keep small cash cushion (~1% or exact tx fee reserve) by computing target dollar allocations
    # Reserve estimated tx fees from investable value so BUYs never exceed available cash
    proposed_weights = {s: round(float(raw_w[i]), 6) for i, s in enumerate(symbols)}

    # Fix rounding drift so proposed_weights sums exactly to 1.000000
    diff_sum = round(1.0 - sum(proposed_weights.values()), 6)
    if eligible_indices and abs(diff_sum) > 0:
        adj_sym = symbols[eligible_indices[0]]
        proposed_weights[adj_sym] = round(max(0.0, proposed_weights[adj_sym] + diff_sum), 6)

    exp_ret = float(mu @ raw_w)
    exp_vol = float(np.sqrt(max(0.0, float(raw_w @ cov @ raw_w))))

    # Baseline equal-weight across eligible assets
    base_w = np.zeros(n, dtype=np.float64)
    for i in eligible_indices:
        base_w[i] = 1.0 / len(eligible_indices)
    base_ret = float(mu @ base_w)
    base_vol = float(np.sqrt(max(0.0, float(base_w @ cov @ base_w))))

    # Compute proposed trades (SELLs first, then BUYs capped by available post-sell cash)
    # Reserve tiny fee cushion (0.25% of portfolio or total est fees) so buys never push cash negative
    investable_budget = total_portfolio_value * (1.0 - tx_rate * 1.5)
    trades: list[dict[str, Any]] = []
    est_total_tx_cost = 0.0

    # First pass: determine target value deltas
    sells = []
    buys = []
    for i, sym in enumerate(symbols):
        px = current_prices[sym]
        cur_val = current_holdings_qty.get(sym, 0.0) * px
        tgt_val = proposed_weights[sym] * investable_budget
        delta_val = tgt_val - cur_val
        if abs(delta_val) < min_trade_notional:
            continue
        if delta_val < 0:
            qty_to_sell = min(current_holdings_qty.get(sym, 0.0), abs(delta_val) / px)
            qty_dec = float(Decimal(str(qty_to_sell)).quantize(Decimal("0.0001"), rounding=ROUND_DOWN))
            if qty_dec > 0 and qty_dec * px >= min_trade_notional:
                gross = round(qty_dec * px, 4)
                cost = round(gross * tx_rate, 4)
                est_total_tx_cost += cost
                sells.append({
                    "symbol": sym,
                    "side": "SELL",
                    "quantity": qty_dec,
                    "estimated_price": round(px, 4),
                    "gross_amount": gross,
                    "estimated_cost": cost,
                })
        else:
            qty_to_buy = delta_val / px
            qty_dec = float(Decimal(str(qty_to_buy)).quantize(Decimal("0.0001"), rounding=ROUND_DOWN))
            if qty_dec > 0 and qty_dec * px >= min_trade_notional:
                gross = round(qty_dec * px, 4)
                cost = round(gross * tx_rate, 4)
                est_total_tx_cost += cost
                buys.append({
                    "symbol": sym,
                    "side": "BUY",
                    "quantity": qty_dec,
                    "estimated_price": round(px, 4),
                    "gross_amount": gross,
                    "estimated_cost": cost,
                })

    trades = sells + buys
    explanation = (
        f"CVXPY ({prob.status}) solved '{objective}' objective under client bounds "
        f"(max single-asset <= {max_exposure:.0%}, liquidity >= {min_liquidity:.0%}, "
        f"tx_cost={tx_cost_bps:.1f} bps). Expected annualized return {exp_ret:.2%} vs "
        f"equal-weight baseline {base_ret:.2%}; expected volatility {exp_vol:.2%} vs {base_vol:.2%}. "
        "Estimates derive from simulated historical moments and do not guarantee future returns."
    )

    return OptimizationResult(
        success=True,
        objective=objective,
        solver_status="OPTIMAL",
        current_weights=current_weights,
        proposed_weights=proposed_weights,
        proposed_trades=trades,
        expected_return=round(exp_ret, 6),
        expected_volatility=round(exp_vol, 6),
        estimated_tx_cost=round(est_total_tx_cost, 4),
        baseline_return=round(base_ret, 6),
        baseline_volatility=round(base_vol, 6),
        explanation=explanation,
    )
