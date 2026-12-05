"""Quantitative portfolio risk engine.

Annualization Assumptions:
    - Trading days per year: 252
    - Annualized volatility: daily_std * sqrt(252)
    - Annualized return (geometric/arithmetic documented): mean(daily_return) * 252
    - Risk-free rate baseline: 3.2% annual (matching CASH_EQ baseline yield)
"""

import math
from typing import Any

import numpy as np
import pandas as pd

from app.risk.cvar import historical_cvar
from app.risk.var import historical_var, parametric_var

TRADING_DAYS_PER_YEAR = 252
RISK_FREE_RATE = 0.032


def compute_simple_returns(prices: list[float]) -> list[float]:
    if len(prices) < 2:
        return []
    arr = np.asarray(prices, dtype=np.float64)
    ret = (arr[1:] - arr[:-1]) / np.where(arr[:-1] == 0, 1.0, arr[:-1])
    return [round(float(x), 8) for x in ret.tolist()]


def compute_log_returns(prices: list[float]) -> list[float]:
    if len(prices) < 2:
        return []
    arr = np.asarray(prices, dtype=np.float64)
    safe = np.maximum(arr, 1e-12)
    ret = np.log(safe[1:] / safe[:-1])
    return [round(float(x), 8) for x in ret.tolist()]


def compute_annualized_volatility(daily_returns: list[float] | np.ndarray) -> float:
    arr = np.asarray(daily_returns, dtype=np.float64)
    if arr.size < 2:
        return 0.0
    return round(float(np.std(arr, ddof=1) * math.sqrt(TRADING_DAYS_PER_YEAR)), 6)


def compute_sharpe_ratio(
    daily_returns: list[float] | np.ndarray,
    risk_free_rate: float = RISK_FREE_RATE,
) -> float:
    arr = np.asarray(daily_returns, dtype=np.float64)
    if arr.size < 2:
        return 0.0
    ann_vol = float(np.std(arr, ddof=1) * math.sqrt(TRADING_DAYS_PER_YEAR))
    if ann_vol < 1e-9:
        return 0.0
    ann_ret = float(np.mean(arr) * TRADING_DAYS_PER_YEAR)
    return round((ann_ret - risk_free_rate) / ann_vol, 6)


def compute_max_drawdown(values_or_returns: list[float], is_returns: bool = False) -> float:
    if len(values_or_returns) == 0:
        return 0.0
    if is_returns:
        arr = np.asarray(values_or_returns, dtype=np.float64)
        equity = np.cumprod(1.0 + arr)
        equity = np.insert(equity, 0, 1.0)
    else:
        equity = np.asarray(values_or_returns, dtype=np.float64)
    running_max = np.maximum.accumulate(equity)
    drawdowns = (running_max - equity) / np.where(running_max == 0, 1.0, running_max)
    return round(float(np.max(drawdowns)), 6)


def compute_hhi_concentration(weights: dict[str, float]) -> float:
    """Herfindahl-Hirschman Index: sum of squared weights in [0, 1]."""
    if not weights:
        return 1.0
    total = sum(max(0.0, float(v)) for v in weights.values())
    if total <= 0:
        return 1.0
    normed = [max(0.0, float(v)) / total for v in weights.values()]
    return round(sum(w * w for w in normed), 6)


def compute_liquidity_ratio(
    weights: dict[str, float],
    cash_weight: float,
    liquidity_scores: dict[str, float],
) -> float:
    """Weighted portfolio liquidity score (cash = 1.0, assets use configured liquidity_score)."""
    asset_liq = sum(
        max(0.0, float(w)) * float(liquidity_scores.get(sym, 0.85))
        for sym, w in weights.items()
    )
    return round(min(1.0, max(0.0, cash_weight + asset_liq)), 6)


def compute_correlation_risk(
    weights: dict[str, float],
    price_history: dict[str, list[float]],
) -> float:
    """Measure weighted off-diagonal correlation exposure (higher = less diversified)."""
    symbols = [s for s, w in weights.items() if w > 1e-6 and s in price_history]
    if len(symbols) < 2:
        return 0.0
    df = pd.DataFrame({s: price_history[s] for s in symbols})
    rets = df.pct_change().dropna()
    if len(rets) < 3:
        return 0.0
    corr = rets.corr().fillna(0.0).to_numpy()
    w = np.array([weights[s] for s in symbols], dtype=np.float64)
    w_sum = w.sum()
    if w_sum <= 0:
        return 0.0
    w = w / w_sum
    # Weighted off-diagonal correlation
    off_diag = corr.copy()
    np.fill_diagonal(off_diag, 0.0)
    denom = 1.0 - float(np.sum(w * w))
    if denom <= 1e-9:
        return 0.0
    corr_risk = float((w @ off_diag @ w) / denom)
    return round(max(-1.0, min(1.0, corr_risk)), 6)


def evaluate_portfolio_risk(
    weights: dict[str, float],
    cash_weight: float,
    price_history: dict[str, list[float]],
    liquidity_scores: dict[str, float],
    max_permitted_drawdown: float = 0.25,
    min_liquidity_ratio: float = 0.10,
) -> dict[str, Any]:
    """Run full quantitative risk evaluation on current or proposed portfolio weights."""
    available = [s for s in weights if s in price_history and len(price_history[s]) >= 2]
    if not available:
        return {
            "volatility": 0.0,
            "sharpe_ratio": 0.0,
            "max_drawdown": 0.0,
            "var_95": 0.0,
            "parametric_var_95": 0.0,
            "cvar_95": 0.0,
            "hhi_concentration": compute_hhi_concentration(weights),
            "liquidity_ratio": compute_liquidity_ratio(weights, cash_weight, liquidity_scores),
            "correlation_risk": 0.0,
            "alert_level": "LOW",
            "alerts": [],
            "methodology": "No price history available",
        }

    df = pd.DataFrame({s: price_history[s] for s in available})
    ret_df = df.pct_change().dropna()
    w_vec = np.array([max(0.0, float(weights.get(s, 0.0))) for s in available], dtype=np.float64)
    # Cash has ~0 daily return variance
    port_daily_returns = (ret_df.to_numpy() @ w_vec) + (cash_weight * (RISK_FREE_RATE / TRADING_DAYS_PER_YEAR))

    vol = compute_annualized_volatility(port_daily_returns)
    sharpe = compute_sharpe_ratio(port_daily_returns)
    mdd = compute_max_drawdown(port_daily_returns.tolist(), is_returns=True)
    var95 = historical_var(port_daily_returns, 0.95)
    pvar95 = parametric_var(port_daily_returns, 0.95)
    cvar95 = historical_cvar(port_daily_returns, 0.95)

    full_weights = dict(weights)
    if cash_weight > 0:
        full_weights["__CASH__"] = cash_weight
    hhi = compute_hhi_concentration(full_weights)
    liq = compute_liquidity_ratio(weights, cash_weight, liquidity_scores)
    corr_risk = compute_correlation_risk(weights, price_history)

    alerts: list[str] = []
    if mdd > max_permitted_drawdown:
        alerts.append(f"Historical drawdown {mdd:.2%} exceeds client limit {max_permitted_drawdown:.2%}")
    if vol > 0.22:
        alerts.append(f"Elevated annualized volatility {vol:.2%}")
    if var95 > 0.03:
        alerts.append(f"95% daily VaR at {var95:.2%}")
    if hhi > 0.45:
        alerts.append(f"High portfolio concentration (HHI={hhi:.3f})")
    if liq < min_liquidity_ratio:
        alerts.append(f"Liquidity score {liq:.2%} below minimum {min_liquidity_ratio:.2%}")

    if mdd > max_permitted_drawdown or var95 > 0.045:
        alert_level = "CRITICAL"
    elif len(alerts) >= 2 or vol > 0.20:
        alert_level = "HIGH"
    elif len(alerts) == 1:
        alert_level = "MEDIUM"
    else:
        alert_level = "LOW"

    return {
        "volatility": vol,
        "sharpe_ratio": sharpe,
        "max_drawdown": mdd,
        "var_95": var95,
        "parametric_var_95": pvar95,
        "cvar_95": cvar95,
        "hhi_concentration": hhi,
        "liquidity_ratio": liq,
        "correlation_risk": corr_risk,
        "alert_level": alert_level,
        "alerts": alerts,
        "methodology": (
            "252-day annualization; empirical historical simulation VaR/CVaR (95%); "
            "risk estimates are statistical backward-looking diagnostics, not loss guarantees."
        ),
    }
