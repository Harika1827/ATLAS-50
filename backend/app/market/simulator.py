"""Reproducible correlated multi-regime market simulator.

Stochastic Model:
    Correlated Geometric Brownian Motion (GBM) with regime-switching drift/volatility
    scaling and optional Poisson-like shock events (crash / recovery):

    r_i(t) = (mu_i - 0.5 * sigma_i^2) * dt + sigma_i * sqrt(dt) * (L * z_t)_i + J_i(t)
    S_i(t) = S_i(t-1) * exp(r_i(t))

    where L is the Cholesky factor of the (optionally stressed) asset correlation matrix
    projected to nearest positive-definite matrix if required, and dt = 1/252.
"""

from datetime import date, timedelta
import math
from typing import Any

import numpy as np

from app.market.indicators import classify_regime, compute_asset_indicators, compute_correlation_matrix
from app.market.scenarios import ASSET_DEFINITIONS, ASSET_SYMBOLS, BASE_CORRELATION_MATRIX, SCENARIOS, ScenarioConfig


def _nearest_positive_definite(corr: np.ndarray) -> np.ndarray:
    """Ensure correlation matrix is symmetric positive definite for Cholesky."""
    sym = 0.5 * (corr + corr.T)
    eigvals, eigvecs = np.linalg.eigh(sym)
    eigvals = np.maximum(eigvals, 1e-6)
    pd_mat = eigvecs @ np.diag(eigvals) @ eigvecs.T
    d = np.sqrt(np.diag(pd_mat))
    normed = pd_mat / np.outer(d, d)
    np.fill_diagonal(normed, 1.0)
    return normed


class MarketSimulator:
    """Generates reproducible 24-month (504 trading day) correlated multi-asset series."""

    TRADING_DAYS_PER_YEAR = 252

    def __init__(self, scenario: str = "bull", seed: int = 42, horizon_days: int = 504):
        if scenario not in SCENARIOS:
            raise ValueError(f"Unknown scenario '{scenario}'. Valid: {sorted(SCENARIOS)}")
        self.scenario_name = scenario
        self.scenario: ScenarioConfig = SCENARIOS[scenario]
        self.seed = seed
        self.horizon_days = horizon_days

    def _build_stressed_correlation(self) -> np.ndarray:
        base = np.array(BASE_CORRELATION_MATRIX, dtype=np.float64)
        stress = self.scenario.correlation_stress
        if stress <= 0.0:
            return _nearest_positive_definite(base)

        stressed = base.copy()
        cash_idx = ASSET_SYMBOLS.index("CASH_EQ")
        for i in range(len(ASSET_SYMBOLS)):
            for j in range(len(ASSET_SYMBOLS)):
                if i == j or i == cash_idx or j == cash_idx:
                    continue
                # Move off-diagonal risky correlations toward +0.75 under stress
                stressed[i, j] = base[i, j] + stress * (0.75 - base[i, j])
        return _nearest_positive_definite(stressed)

    def generate(self) -> dict[str, Any]:
        """Generate full simulated market dataset and summary indicators."""
        rng = np.random.default_rng(self.seed)
        dt = 1.0 / self.TRADING_DAYS_PER_YEAR
        n_assets = len(ASSET_DEFINITIONS)

        corr = self._build_stressed_correlation()
        chol = np.linalg.cholesky(corr)

        drifts = np.zeros(n_assets, dtype=np.float64)
        vols = np.zeros(n_assets, dtype=np.float64)
        prices = np.zeros((self.horizon_days, n_assets), dtype=np.float64)

        for idx, asset in enumerate(ASSET_DEFINITIONS):
            prices[0, idx] = asset["initial_price"]
            sym = asset["symbol"]
            base_drift = asset["annual_drift"]
            base_vol = asset["annual_volatility"]

            if sym in ("EQ_IDX", "BROAD_ETF"):
                drifts[idx] = base_drift + self.scenario.equity_drift_shift
                vols[idx] = base_vol * self.scenario.vol_multiplier
            elif sym in ("GOV_BOND", "CORP_BOND"):
                shift = self.scenario.bond_drift_shift
                if sym == "CORP_BOND" and self.scenario.name == "liquidity_stress":
                    shift -= 0.04
                drifts[idx] = base_drift + shift
                vols[idx] = base_vol * (1.0 + 0.5 * (self.scenario.vol_multiplier - 1.0))
            elif sym == "GOLD":
                drifts[idx] = base_drift + (0.04 if self.scenario.name in ("crash", "bear") else 0.0)
                vols[idx] = base_vol * (1.0 + 0.4 * (self.scenario.vol_multiplier - 1.0))
            else:  # CASH_EQ
                drifts[idx] = base_drift
                vols[idx] = base_vol

        daily_returns = np.zeros((self.horizon_days, n_assets), dtype=np.float64)
        log_returns = np.zeros((self.horizon_days, n_assets), dtype=np.float64)

        start_date = date(2025, 1, 2)
        dates: list[str] = []
        current_date = start_date
        for _ in range(self.horizon_days):
            while current_date.weekday() >= 5:
                current_date += timedelta(days=1)
            dates.append(current_date.isoformat())
            current_date += timedelta(days=1)

        # Simulate day by day with optional deterministic shock window
        shock_day = self.scenario.shock_day
        for t in range(1, self.horizon_days):
            z = rng.standard_normal(n_assets)
            corr_z = chol @ z
            step_log_ret = (drifts - 0.5 * (vols ** 2)) * dt + vols * math.sqrt(dt) * corr_z

            # Apply multi-day jump shock for crash/recovery scenarios
            if shock_day is not None and shock_day <= t < shock_day + 5:
                for idx, asset in enumerate(ASSET_DEFINITIONS):
                    if asset["symbol"] in ("EQ_IDX", "BROAD_ETF"):
                        step_log_ret[idx] += self.scenario.shock_magnitude / 5.0
                    elif asset["symbol"] == "CORP_BOND":
                        step_log_ret[idx] += (self.scenario.shock_magnitude * 0.35) / 5.0
                    elif asset["symbol"] == "GOV_BOND":
                        step_log_ret[idx] += 0.008  # Flight to safety
                    elif asset["symbol"] == "GOLD":
                        step_log_ret[idx] += 0.006

            # Recovery rebound drift after initial shock
            if self.scenario.name == "recovery" and shock_day is not None and t >= shock_day + 10:
                for idx, asset in enumerate(ASSET_DEFINITIONS):
                    if asset["symbol"] in ("EQ_IDX", "BROAD_ETF"):
                        step_log_ret[idx] += 0.0012

            log_returns[t] = step_log_ret
            prices[t] = prices[t - 1] * np.exp(step_log_ret)
            daily_returns[t] = (prices[t] / prices[t - 1]) - 1.0

        series_by_symbol: dict[str, list[float]] = {}
        indicators_by_symbol: dict[str, dict] = {}
        for idx, sym in enumerate(ASSET_SYMBOLS):
            p_list = [round(float(x), 4) for x in prices[:, idx].tolist()]
            series_by_symbol[sym] = p_list
            indicators_by_symbol[sym] = compute_asset_indicators(p_list)

        eq_ind = indicators_by_symbol["EQ_IDX"]
        latest_eq_vol = eq_ind["rolling_volatility_20d"][-1] if eq_ind["rolling_volatility_20d"] else 0.0
        latest_eq_dd = abs(eq_ind["drawdowns"][-1]) if eq_ind["drawdowns"] else 0.0
        detected_regime = classify_regime(
            eq_ind["daily_returns"],
            latest_eq_vol,
            latest_eq_dd,
        )

        corr_dict = compute_correlation_matrix(series_by_symbol)

        return {
            "scenario": self.scenario_name,
            "scenario_label": self.scenario.label,
            "scenario_description": self.scenario.description,
            "seed": self.seed,
            "horizon_days": self.horizon_days,
            "liquidity_penalty_bps": self.scenario.liquidity_penalty_bps,
            "dates": dates,
            "prices": series_by_symbol,
            "indicators": indicators_by_symbol,
            "correlation_matrix": corr_dict,
            "detected_regime": detected_regime,
        }


def calculate_market_impact_bps(
    trade_notional: float,
    portfolio_value: float,
    liquidity_score: float,
    scenario_penalty_bps: float = 0.0,
) -> float:
    """Estimate realistic slippage/market impact in basis points."""
    if portfolio_value <= 0:
        return 0.0
    participation = min(1.0, abs(trade_notional) / max(portfolio_value, 1.0))
    illiquidity = max(0.05, 1.1 - liquidity_score)
    impact = 2.0 + 35.0 * participation * illiquidity + scenario_penalty_bps
    return round(impact, 3)
