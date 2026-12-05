"""Unit tests for the reproducible correlated market simulator and indicators."""

import pytest

from app.market.scenarios import ASSET_SYMBOLS, SCENARIOS
from app.market.simulator import MarketSimulator, calculate_market_impact_bps


def test_simulator_reproducibility_by_seed():
    s1 = MarketSimulator(scenario="bull", seed=42, horizon_days=504).generate()
    s2 = MarketSimulator(scenario="bull", seed=42, horizon_days=504).generate()
    s3 = MarketSimulator(scenario="bull", seed=99, horizon_days=504).generate()

    assert s1["prices"] == s2["prices"]
    assert s1["prices"] != s3["prices"]
    assert len(s1["dates"]) == 504
    assert set(s1["prices"].keys()) == set(ASSET_SYMBOLS)


@pytest.mark.parametrize("scenario_name", list(SCENARIOS.keys()))
def test_all_seven_scenarios_generate_positive_prices_and_indicators(scenario_name: str):
    data = MarketSimulator(scenario=scenario_name, seed=42, horizon_days=504).generate()
    for sym in ASSET_SYMBOLS:
        pxs = data["prices"][sym]
        assert len(pxs) == 504
        assert all(p > 0 for p in pxs)
        ind = data["indicators"][sym]
        assert len(ind["daily_returns"]) == 504
        assert len(ind["rolling_volatility_20d"]) == 504
        assert ind["max_drawdown"] >= 0.0


def test_crash_scenario_exhibits_higher_drawdown_than_bull():
    bull = MarketSimulator(scenario="bull", seed=42, horizon_days=504).generate()
    crash = MarketSimulator(scenario="crash", seed=42, horizon_days=504).generate()
    assert crash["indicators"]["EQ_IDX"]["max_drawdown"] > bull["indicators"]["EQ_IDX"]["max_drawdown"]
    assert crash["indicators"]["EQ_IDX"]["max_drawdown"] >= 0.18


def test_correlated_assets_not_independent():
    data = MarketSimulator(scenario="bull", seed=42, horizon_days=504).generate()
    corr = data["correlation_matrix"]
    # EQ_IDX and BROAD_ETF are modeled with strong positive correlation (~0.88)
    assert corr["EQ_IDX"]["BROAD_ETF"] > 0.70
    # EQ_IDX and GOV_BOND are negatively correlated in base regime
    assert corr["EQ_IDX"]["GOV_BOND"] < 0.15


def test_market_impact_increases_with_illiquidity():
    liq_impact = calculate_market_impact_bps(50_000, 1_000_000, liquidity_score=0.98)
    illiq_impact = calculate_market_impact_bps(50_000, 1_000_000, liquidity_score=0.50, scenario_penalty_bps=25.0)
    assert illiq_impact > liq_impact
