"""Portfolio valuation, drift calculation, and performance series helpers."""

from decimal import Decimal
from typing import Any

import numpy as np
import pandas as pd


def compute_portfolio_weights(
    holdings_by_symbol: dict[str, Decimal],
    prices_by_symbol: dict[str, Decimal],
    cash_balance: Decimal,
) -> tuple[Decimal, dict[str, float], float]:
    """Compute total portfolio value, asset weights, and cash weight."""
    asset_values: dict[str, Decimal] = {}
    total_assets = Decimal("0")
    for sym, qty in holdings_by_symbol.items():
        px = prices_by_symbol.get(sym, Decimal("0"))
        val = qty * px
        asset_values[sym] = val
        total_assets += val

    total_value = cash_balance + total_assets
    if total_value <= Decimal("0"):
        return Decimal("0"), {sym: 0.0 for sym in holdings_by_symbol}, 1.0

    weights = {
        sym: round(float(val / total_value), 6)
        for sym, val in asset_values.items()
    }
    cash_weight = round(float(cash_balance / total_value), 6)
    return total_value, weights, cash_weight


def compute_allocation_drift(
    current_weights: dict[str, float],
    target_weights: dict[str, float],
) -> dict[str, Any]:
    """Calculate per-asset and max/L1 allocation drift vs target weights."""
    all_syms = sorted(set(current_weights.keys()) | set(target_weights.keys()))
    per_asset = {}
    max_abs_drift = 0.0
    total_abs_drift = 0.0
    for sym in all_syms:
        cur = float(current_weights.get(sym, 0.0))
        tgt = float(target_weights.get(sym, 0.0))
        diff = round(cur - tgt, 6)
        per_asset[sym] = diff
        max_abs_drift = max(max_abs_drift, abs(diff))
        total_abs_drift += abs(diff)
    return {
        "per_asset_drift": per_asset,
        "max_abs_drift": round(max_abs_drift, 6),
        "l1_drift": round(total_abs_drift, 6),
    }


def compute_simulated_performance_series(
    holdings_by_symbol: dict[str, float],
    cash_balance: float,
    price_history: dict[str, list[float]],
    dates: list[str],
    initial_capital: float,
) -> list[dict[str, Any]]:
    """Reconstruct historical value curve of current portfolio weights across simulated days."""
    if not dates:
        return []
    available = [s for s in holdings_by_symbol if s in price_history and len(price_history[s]) == len(dates)]
    if not available:
        return []

    df = pd.DataFrame({s: price_history[s] for s in available})
    # Value at each day holding current quantities + cash
    qty_vec = np.array([holdings_by_symbol.get(s, 0.0) for s in available], dtype=np.float64)
    values = df.to_numpy() @ qty_vec + cash_balance
    # Normalize benchmark equal-weight to initial_capital
    norm_df = df / df.iloc[0]
    eq_bench = norm_df.mean(axis=1).to_numpy() * initial_capital

    peak = np.maximum.accumulate(values)
    dd = (values - peak) / np.where(peak == 0, 1.0, peak)

    series = []
    step = max(1, len(dates) // 120)  # Downsample cleanly for charts while keeping last point
    indices = list(range(0, len(dates), step))
    if indices[-1] != len(dates) - 1:
        indices.append(len(dates) - 1)

    for i in indices:
        v = float(values[i])
        ret = (v - initial_capital) / initial_capital if initial_capital > 0 else 0.0
        series.append(
            {
                "day": i,
                "date": dates[i],
                "portfolio_value": round(v, 2),
                "benchmark_value": round(float(eq_bench[i]), 2),
                "cumulative_return": round(ret, 6),
                "drawdown": round(float(dd[i]), 6),
            }
        )
    return series
