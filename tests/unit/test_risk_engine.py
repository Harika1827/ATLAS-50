"""Numerical unit tests on small known datasets for the Financial Risk Engine."""

import math
import pytest

from app.risk.cvar import historical_cvar
from app.risk.risk_engine import (
    compute_annualized_volatility,
    compute_hhi_concentration,
    compute_liquidity_ratio,
    compute_log_returns,
    compute_max_drawdown,
    compute_sharpe_ratio,
    compute_simple_returns,
)
from app.risk.var import historical_var, parametric_var


def test_simple_and_log_returns_known_series():
    prices = [100.0, 110.0, 99.0]
    simple = compute_simple_returns(prices)
    logs = compute_log_returns(prices)
    assert simple == pytest.approx([0.10, -0.10], abs=1e-6)
    assert logs == pytest.approx([math.log(1.1), math.log(0.9)], abs=1e-6)


def test_max_drawdown_known_equity_curve():
    # Peak at 120, trough at 90 -> drawdown = 30 / 120 = 0.25
    equity = [100.0, 120.0, 108.0, 90.0, 115.0]
    assert compute_max_drawdown(equity, is_returns=False) == pytest.approx(0.25, abs=1e-6)


def test_historical_var_and_cvar_known_distribution():
    # 20 returns: -0.10, -0.05, -0.02, and 17 positive returns
    rets = [-0.10, -0.05, -0.02] + [0.01] * 17
    var95 = historical_var(rets, confidence=0.95)
    cvar95 = historical_cvar(rets, confidence=0.95)
    pvar95 = parametric_var(rets, confidence=0.95)
    assert var95 > 0.04
    assert cvar95 >= var95
    assert pvar95 > 0.0


def test_volatility_and_sharpe_known_series():
    rets = [0.01, -0.005, 0.008, -0.002, 0.006]
    vol = compute_annualized_volatility(rets)
    sharpe = compute_sharpe_ratio(rets, risk_free_rate=0.03)
    assert vol > 0.05
    assert sharpe > 0.0


def test_hhi_and_liquidity_ratio():
    equal = {"A": 0.25, "B": 0.25, "C": 0.25, "D": 0.25}
    conc = {"A": 0.85, "B": 0.15}
    assert compute_hhi_concentration(equal) == pytest.approx(0.25, abs=1e-6)
    assert compute_hhi_concentration(conc) == pytest.approx(0.745, abs=1e-6)

    liq = compute_liquidity_ratio({"EQ_IDX": 0.50, "CASH_EQ": 0.40}, cash_weight=0.10, liquidity_scores={"EQ_IDX": 0.90, "CASH_EQ": 1.00})
    assert liq == pytest.approx(0.95, abs=1e-6)
