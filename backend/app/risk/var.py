"""Historical and parametric Value at Risk (VaR) calculations."""

import numpy as np
from scipy.stats import norm


def historical_var(returns: list[float] | np.ndarray, confidence: float = 0.95) -> float:
    """Compute positive loss Value at Risk via empirical historical quantile.

    Example: 95% VaR of 0.021 means 95% of daily returns exceed -2.1%.
    """
    arr = np.asarray(returns, dtype=np.float64)
    if arr.size == 0:
        return 0.0
    alpha = 1.0 - confidence
    quantile = float(np.quantile(arr, alpha))
    return round(max(0.0, -quantile), 6)


def parametric_var(returns: list[float] | np.ndarray, confidence: float = 0.95) -> float:
    """Compute Gaussian parametric daily VaR (documented normal assumption)."""
    arr = np.asarray(returns, dtype=np.float64)
    if arr.size < 2:
        return 0.0
    mu = float(np.mean(arr))
    sigma = float(np.std(arr, ddof=1))
    if sigma == 0.0:
        return round(max(0.0, -mu), 6)
    z = float(norm.ppf(1.0 - confidence))
    var_val = -(mu + z * sigma)
    return round(max(0.0, var_val), 6)
