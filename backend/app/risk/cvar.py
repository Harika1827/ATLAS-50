"""Conditional Value at Risk (CVaR / Expected Shortfall) calculations."""

import numpy as np


def historical_cvar(returns: list[float] | np.ndarray, confidence: float = 0.95) -> float:
    """Compute Conditional Value at Risk (Expected Shortfall) at given confidence.

    Measures expected loss conditional on losses falling in the worst (1 - confidence) tail.
    """
    arr = np.asarray(returns, dtype=np.float64)
    if arr.size == 0:
        return 0.0
    alpha = 1.0 - confidence
    cutoff = float(np.quantile(arr, alpha))
    tail = arr[arr <= cutoff]
    if tail.size == 0:
        return round(max(0.0, -cutoff), 6)
    return round(max(0.0, -float(np.mean(tail))), 6)
