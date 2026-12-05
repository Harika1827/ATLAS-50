"""Unit tests for CVXPY convex optimizer and rebalancing engine."""

from app.market.scenarios import ASSET_DEFINITIONS, ASSET_SYMBOLS
from app.market.simulator import MarketSimulator
from app.portfolio.optimizer import optimize_portfolio
from app.portfolio.rebalancer import evaluate_rebalance_need


def _sample_market():
    sim = MarketSimulator(scenario="bull", seed=42, horizon_days=252).generate()
    px = {s: sim["prices"][s][-1] for s in ASSET_SYMBOLS}
    liq = {a["symbol"]: a["liquidity_score"] for a in ASSET_DEFINITIONS}
    return sim["prices"], px, liq


def test_optimizer_respects_bounds_and_restricted_assets():
    history, prices, liq = _sample_market()
    holdings = {s: 100.0 for s in ASSET_SYMBOLS}
    constraints = {
        "max_single_asset_exposure": 0.35,
        "min_liquidity_ratio": 0.20,
        "restricted_assets": ["EQ_IDX"],
        "permitted_assets": ["GOV_BOND", "CORP_BOND", "GOLD", "CASH_EQ", "BROAD_ETF"],
        "tx_cost_bps": 10.0,
        "target_weights": {"GOV_BOND": 0.35, "CORP_BOND": 0.25, "GOLD": 0.10, "CASH_EQ": 0.20, "BROAD_ETF": 0.10},
    }
    res = optimize_portfolio(
        symbols=ASSET_SYMBOLS,
        price_history=history,
        current_prices=prices,
        current_holdings_qty=holdings,
        cash_balance=25_000.0,
        constraints_cfg=constraints,
        liquidity_scores=liq,
        objective="risk_constrained",
    )
    assert res.success is True
    assert res.solver_status == "OPTIMAL"
    assert res.proposed_weights["EQ_IDX"] == 0.0
    assert sum(res.proposed_weights.values()) == pytest_approx_1()
    for w in res.proposed_weights.values():
        assert -1e-6 <= w <= 0.35 + 1e-4


def pytest_approx_1():
    import pytest
    return pytest.approx(1.0, abs=1e-4)


def test_infeasible_constraints_return_controlled_failure():
    history, prices, liq = _sample_market()
    holdings = {s: 10.0 for s in ASSET_SYMBOLS}
    # Only 2 permitted assets with max 30% each => max total 60% < 100% -> INFEASIBLE
    constraints = {
        "max_single_asset_exposure": 0.30,
        "min_liquidity_ratio": 0.10,
        "restricted_assets": ["EQ_IDX", "CORP_BOND", "GOLD", "BROAD_ETF"],
        "permitted_assets": ["GOV_BOND", "CASH_EQ"],
        "tx_cost_bps": 10.0,
    }
    res = optimize_portfolio(
        symbols=ASSET_SYMBOLS,
        price_history=history,
        current_prices=prices,
        current_holdings_qty=holdings,
        cash_balance=10_000.0,
        constraints_cfg=constraints,
        liquidity_scores=liq,
    )
    assert res.success is False
    assert res.solver_status == "INFEASIBLE"
    assert res.proposed_trades == []


def test_rebalance_cooldown_and_drift_detection():
    cur = {"EQ_IDX": 0.42, "GOV_BOND": 0.28, "CASH_EQ": 0.30}
    tgt = {"EQ_IDX": 0.30, "GOV_BOND": 0.40, "CASH_EQ": 0.30}

    cooldown_res = evaluate_rebalance_need(cur, tgt, rebalance_threshold=0.05, current_day=10, last_rebalanced_day=8, cooldown_days=5)
    assert cooldown_res["should_rebalance"] is False
    assert cooldown_res["in_cooldown"] is True

    ready_res = evaluate_rebalance_need(cur, tgt, rebalance_threshold=0.05, current_day=20, last_rebalanced_day=8, cooldown_days=5)
    assert ready_res["should_rebalance"] is True
    assert ready_res["exceeds_threshold"] is True
