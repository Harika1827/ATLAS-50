"""Market quantitative indicators and regime diagnostics."""

import math
import numpy as np
import pandas as pd


def compute_asset_indicators(prices: list[float]) -> dict:
    """Compute returns, rolling volatility, moving averages, and drawdowns from a price series."""
    if len(prices) < 2:
        return {
            "daily_returns": [],
            "cumulative_returns": [],
            "rolling_volatility_20d": [],
            "ma_20": prices[:],
            "ma_50": prices[:],
            "drawdowns": [0.0 for _ in prices],
            "max_drawdown": 0.0,
            "annualized_volatility": 0.0,
            "total_return": 0.0,
        }

    s = pd.Series(prices, dtype="float64")
    daily_ret = s.pct_change().fillna(0.0)
    cum_ret = (s / s.iloc[0]) - 1.0
    roll_vol = daily_ret.rolling(window=20, min_periods=2).std().fillna(0.0) * math.sqrt(252.0)
    ma_20 = s.rolling(window=20, min_periods=1).mean()
    ma_50 = s.rolling(window=50, min_periods=1).mean()
    running_max = s.cummax()
    drawdown = (s - running_max) / running_max

    ann_vol = float(daily_ret.iloc[1:].std(ddof=1) * math.sqrt(252.0)) if len(daily_ret) > 2 else 0.0

    return {
        "daily_returns": [round(float(x), 6) for x in daily_ret.tolist()],
        "cumulative_returns": [round(float(x), 6) for x in cum_ret.tolist()],
        "rolling_volatility_20d": [round(float(x), 6) for x in roll_vol.tolist()],
        "ma_20": [round(float(x), 4) for x in ma_20.tolist()],
        "ma_50": [round(float(x), 4) for x in ma_50.tolist()],
        "drawdowns": [round(float(x), 6) for x in drawdown.tolist()],
        "max_drawdown": round(float(abs(drawdown.min())), 6),
        "annualized_volatility": round(ann_vol, 6),
        "total_return": round(float(cum_ret.iloc[-1]), 6),
    }


def compute_correlation_matrix(price_matrix: dict[str, list[float]]) -> dict[str, dict[str, float]]:
    """Compute empirical return correlation matrix across assets."""
    df = pd.DataFrame(price_matrix)
    if len(df) < 3:
        cols = list(df.columns)
        return {c: {c2: (1.0 if c == c2 else 0.0) for c2 in cols} for c in cols}
    returns_df = df.pct_change().dropna()
    corr = returns_df.corr().fillna(0.0)
    result: dict[str, dict[str, float]] = {}
    for row_sym in corr.index:
        result[str(row_sym)] = {
            str(col_sym): round(float(corr.loc[row_sym, col_sym]), 4)
            for col_sym in corr.columns
        }
    return result


def classify_regime(
    equity_returns: list[float],
    rolling_vol: float,
    drawdown: float,
) -> str:
    """Classify the current market regime from rolling statistics."""
    if drawdown >= 0.15 and rolling_vol >= 0.28:
        return "CRASH"
    if rolling_vol >= 0.25:
        return "HIGH_VOLATILITY"
    recent = equity_returns[-20:] if len(equity_returns) >= 20 else equity_returns
    mean_20 = float(np.mean(recent)) * 252.0 if recent else 0.0
    if mean_20 > 0.08:
        return "BULL"
    if mean_20 < -0.08:
        return "BEAR"
    return "SIDEWAYS"
