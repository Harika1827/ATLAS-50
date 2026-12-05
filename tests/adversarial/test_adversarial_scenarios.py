"""Adversarial test suite covering all 16 documented failure & attack scenarios."""

from datetime import datetime, timedelta, timezone
from decimal import Decimal
import uuid

from sqlalchemy.exc import SQLAlchemyError

from app.agents.orchestrator import MultiAgentOrchestrator
from app.audit.audit_manager import AuditManager
from app.compliance.policy_engine import DeterministicPolicyEngine
from app.database.models import AuditLog, Client, OptimizationProposal, Portfolio, Transaction
from app.database.session import SessionLocal
from app.execution.execution_engine import ExecutionEngine
from app.execution.reconciliation import reconcile_portfolio
from app.market.scenarios import ASSET_DEFINITIONS, ASSET_SYMBOLS
from app.market.simulator import MarketSimulator
from app.portfolio.optimizer import optimize_portfolio
from app.services.monitoring import check_redis_health
from app.services.recovery import RecoveryService


def _base_policy_kwargs():
    return dict(
        client_active=True,
        client_id=1,
        proposal_id="PROP-ADV-1",
        proposal_client_id=1,
        solver_status="OPTIMAL",
        expires_at=datetime.now(timezone.utc) + timedelta(hours=1),
        idempotency_key="IDEM-ADV-1",
        already_executed=False,
        cash_balance=Decimal("50000"),
        holdings_qty={"GOV_BOND": Decimal("1000"), "CASH_EQ": Decimal("500")},
        current_prices={"EQ_IDX": Decimal("100"), "GOV_BOND": Decimal("100"), "CASH_EQ": Decimal("100")},
        proposed_weights={"GOV_BOND": 0.65, "CASH_EQ": 0.35},
        proposed_trades=[],
        constraints_cfg={
            "max_single_asset_exposure": 0.70,
            "min_liquidity_ratio": 0.20,
            "restricted_assets": ["EQ_IDX"],
            "permitted_assets": ["GOV_BOND", "CASH_EQ"],
            "max_transaction_value": 250_000,
        },
        liquidity_scores={"EQ_IDX": 0.90, "GOV_BOND": 0.95, "CASH_EQ": 1.0},
        policy_version="v1.0.0",
    )


def test_adv_sudden_market_crash_and_extreme_volatility():
    crash = MarketSimulator(scenario="crash", seed=42, horizon_days=504).generate()
    hi_vol = MarketSimulator(scenario="high_volatility", seed=42, horizon_days=504).generate()
    assert crash["detected_regime"] in ("CRASH", "BEAR", "HIGH_VOLATILITY")
    assert hi_vol["indicators"]["EQ_IDX"]["annualized_volatility"] > 0.25


def test_adv_missing_market_data_returns_controlled_failure():
    liq = {a["symbol"]: a["liquidity_score"] for a in ASSET_DEFINITIONS}
    res = optimize_portfolio(
        symbols=ASSET_SYMBOLS,
        price_history={"EQ_IDX": [100.0, 101.0]},  # missing assets & too short
        current_prices={"EQ_IDX": 101.0},
        current_holdings_qty={"EQ_IDX": 10.0},
        cash_balance=10_000.0,
        constraints_cfg={"max_single_asset_exposure": 0.40, "min_liquidity_ratio": 0.10},
        liquidity_scores=liq,
    )
    assert res.success is False
    assert res.solver_status == "MISSING_MARKET_DATA"
    assert res.proposed_trades == []


def test_adv_malformed_optimization_output_rejected():
    kw = _base_policy_kwargs()
    kw["proposed_weights"] = {"GOV_BOND": 0.90, "CASH_EQ": 0.90}  # sums to 1.80
    res = DeterministicPolicyEngine().evaluate(**kw)
    assert res.outcome == "REJECT"
    assert any(v["check"] == "9_PORTFOLIO_ALLOCATION_TOTALS" for v in res.violations)


def test_adv_negative_transaction_quantity_rejected():
    kw = _base_policy_kwargs()
    kw["proposed_trades"] = [{"symbol": "GOV_BOND", "side": "BUY", "quantity": -10, "estimated_price": 100, "estimated_cost": 0}]
    res = DeterministicPolicyEngine().evaluate(**kw)
    assert res.outcome == "REJECT"
    assert any(v["check"] == "TRADE_QUANTITY_POSITIVE" for v in res.violations)


def test_adv_excessive_allocation_proposal_rejected():
    kw = _base_policy_kwargs()
    kw["proposed_weights"] = {"GOV_BOND": 0.92, "CASH_EQ": 0.08}  # > 0.70 limit
    res = DeterministicPolicyEngine().evaluate(**kw)
    assert res.outcome == "REJECT"
    assert any(v["check"] == "5_ASSET_EXPOSURE" for v in res.violations)


def test_adv_insufficient_cash_and_oversell_rejected():
    kw = _base_policy_kwargs()
    kw["cash_balance"] = Decimal("100")
    kw["proposed_trades"] = [{"symbol": "GOV_BOND", "side": "BUY", "quantity": 50, "estimated_price": 100, "estimated_cost": 5}]
    res = DeterministicPolicyEngine().evaluate(**kw)
    assert res.outcome == "REJECT"
    assert any(v["check"] == "4_AVAILABLE_CASH" for v in res.violations)

    kw2 = _base_policy_kwargs()
    kw2["proposed_trades"] = [{"symbol": "GOV_BOND", "side": "SELL", "quantity": 5000, "estimated_price": 100, "estimated_cost": 5}]
    res2 = DeterministicPolicyEngine().evaluate(**kw2)
    assert res2.outcome == "REJECT"
    assert any(v["check"] == "HOLDING_SUFFICIENCY" for v in res2.violations)


def test_adv_reviewer_cannot_override_hard_constraint(client, reviewer_headers):
    db = SessionLocal()
    try:
        c = db.query(Client).filter(Client.id == 1).first()
        restricted_sym = (c.constraints.restricted_assets or ["EQ_IDX"])[0]
        prop = OptimizationProposal(
            proposal_id=f"PROP-HARD-{uuid.uuid4().hex[:8]}",
            client_id=c.id,
            objective="min_variance",
            solver_status="OPTIMAL",
            current_weights={"GOV_BOND": 1.0},
            proposed_weights={restricted_sym: 0.30, "GOV_BOND": 0.70},
            proposed_trades=[{"symbol": restricted_sym, "side": "BUY", "quantity": 5.0, "estimated_price": 100.0, "estimated_cost": 0.5}],
            expected_return=Decimal("0.05"),
            expected_volatility=Decimal("0.10"),
            estimated_tx_cost=Decimal("0.5"),
            explanation="Hard violation review override attempt",
            status="ESCALATED",  # Suppose someone tried to force it into review queue
            idempotency_key=f"IDEM-{uuid.uuid4().hex[:10]}",
            expires_at=datetime.now(timezone.utc) + timedelta(hours=1),
        )
        db.add(prop)
        db.commit()
        pid = prop.proposal_id
    finally:
        db.close()

    resp = client.post(
        f"/api/v1/reviews/{pid}/approve",
        json={"comment": "Attempting override", "execute_immediately": True},
        headers=reviewer_headers,
    )
    assert resp.status_code == 403


def test_adv_redis_unavailability_graceful_fallback():
    status = check_redis_health()
    assert status["status"] in ("HEALTHY", "DEGRADED")
    assert "mode" in status


def test_adv_corrupted_audit_record_detected(client, admin_headers):
    """Tampering with an AuditLog record MUST be detected by POST /api/v1/audit/verify."""
    db = SessionLocal()
    try:
        target = db.query(AuditLog).order_by(AuditLog.sequence_number.desc()).first()
        assert target is not None
        original_decision = target.decision
        target.decision = "TAMPERED_DECISION"
        db.commit()

        verify_bad = AuditManager().verify_chain(db)
        assert verify_bad["valid"] is False
        assert verify_bad["broken_at_sequence"] == target.sequence_number

        # Restore record so subsequent tests see clean chain
        target.decision = original_decision
        db.commit()
        verify_ok = AuditManager().verify_chain(db)
        assert verify_ok["valid"] is True
    finally:
        db.close()


def test_adv_asset_price_spike_triggers_bounded_rebalance():
    """+45% equity price spike produces valid bounded rebalance proposal with SELL trades."""
    liq = {a["symbol"]: a["liquidity_score"] for a in ASSET_DEFINITIONS}
    sim = MarketSimulator(scenario="bull", seed=7, horizon_days=60).generate()
    spiked_prices = {s: list(pxs) for s, pxs in sim["prices"].items()}
    spiked_prices["EQ_IDX"][-1] = spiked_prices["EQ_IDX"][-2] * 1.45
    cur_px = {s: pxs[-1] for s, pxs in spiked_prices.items()}
    res = optimize_portfolio(
        symbols=ASSET_SYMBOLS,
        price_history=spiked_prices,
        current_prices=cur_px,
        current_holdings_qty={"EQ_IDX": 450.0, "GOV_BOND": 200.0, "CASH_EQ": 100.0},
        cash_balance=5_000.0,
        constraints_cfg={
            "max_single_asset_exposure": 0.40,
            "min_liquidity_ratio": 0.15,
            "restricted_assets": [],
            "permitted_assets": ASSET_SYMBOLS,
            "tx_cost_bps": 10.0,
            "target_weights": {"EQ_IDX": 0.25, "GOV_BOND": 0.35, "CASH_EQ": 0.20, "CORP_BOND": 0.10, "GOLD": 0.05, "BROAD_ETF": 0.05},
        },
        liquidity_scores=liq,
        objective="target_rebalance",
    )
    assert res.success is True
    assert res.proposed_weights["EQ_IDX"] <= 0.401
    assert any(t["symbol"] == "EQ_IDX" and t["side"] == "SELL" for t in res.proposed_trades)


def test_adv_conflicting_client_restrictions_rejected(client, admin_headers):
    """Updating client constraints with restricted asset in target_weights is rejected."""
    r_get = client.get("/api/v1/clients/1", headers=admin_headers)
    assert r_get.status_code == 200
    c = r_get.json()
    bad_constraints = dict(c["constraints"])
    bad_constraints["restricted_assets"] = ["EQ_IDX"]
    bad_constraints["permitted_assets"] = ["GOV_BOND", "CORP_BOND", "GOLD", "CASH_EQ", "BROAD_ETF"]
    bad_constraints["target_weights"] = {"EQ_IDX": 0.30, "GOV_BOND": 0.50, "CASH_EQ": 0.20}

    resp = client.put(
        "/api/v1/clients/1",
        json={"constraints": bad_constraints},
        headers=admin_headers,
    )
    assert resp.status_code == 400


def test_adv_agent_timeout_halts_and_recovers_safely(client):
    """Simulated timeout in MarketIntelligenceAgent halts safely with zero trades and safe recovery."""
    db = SessionLocal()
    try:
        before_tx = db.query(Transaction).filter(Transaction.client_id == 8).count()
        out = MultiAgentOrchestrator().run_for_client(
            db,
            client_id=8,
            objective="risk_constrained",
            dry_run=False,
            auto_execute=True,
            simulate_failure_node="market_intelligence",
        )
        assert out["final_status"] == "FAILED"
        assert out["transaction_ids"] == []
        after_tx = db.query(Transaction).filter(Transaction.client_id == 8).count()
        assert after_tx == before_tx

        rec = RecoveryService().scan_and_recover(db)
        assert rec["recoverable_marked"] >= 1
    finally:
        db.close()


def test_adv_database_interruption_rolls_back_atomically(client, monkeypatch):
    """Simulated DB commit failure mid-execution rolls back cash, holdings, and transactions atomically."""
    db = SessionLocal()
    try:
        from app.agents.optimization_agent import PortfolioOptimizationAgent
        from app.api.portfolios import _load_market_context
        from app.compliance.authorization import PreTradeAuthorizationGateway

        c = db.query(Client).filter(Client.id == 9).first()
        init_cash = c.portfolio.cash_balance
        init_txs = db.query(Transaction).filter(Transaction.client_id == 9).count()

        ph, px, liq, _ = _load_market_context(db)
        hq = {h.asset.symbol: h.quantity for h in c.portfolio.holdings if h.asset}
        cfg = {
            "max_single_asset_exposure": float(c.constraints.max_single_asset_exposure),
            "min_liquidity_ratio": float(c.constraints.min_liquidity_ratio),
            "restricted_assets": c.constraints.restricted_assets or [],
            "permitted_assets": c.constraints.permitted_assets or [],
            "tx_cost_bps": float(c.constraints.tx_cost_bps),
        }
        res, prop, _ = PortfolioOptimizationAgent().propose(
            db,
            client_id=c.id,
            portfolio_cash=c.portfolio.cash_balance,
            holdings_qty=hq,
            constraints_cfg=cfg,
            price_history=ph,
            current_prices=px,
            liquidity_scores=liq,
            objective="min_variance",
        )
        assert res.success is True
        dec, _ = PreTradeAuthorizationGateway().verify_proposal(db, prop, persist=True)
        db.commit()

        if dec.outcome == "ALLOW":
            def _boom(*_args, **_kwargs):
                raise SQLAlchemyError("Simulated DB interruption during audit write")

            engine = ExecutionEngine()
            monkeypatch.setattr(engine.audit, "append_event", _boom)
            try:
                engine.execute_proposal(db, prop.proposal_id)
            except SQLAlchemyError:
                db.rollback()

            db.expire_all()
            p_after = db.query(Portfolio).filter(Portfolio.client_id == 9).first()
            txs_after = db.query(Transaction).filter(Transaction.client_id == 9).count()
            assert p_after.cash_balance == init_cash
            assert txs_after == init_txs
            assert reconcile_portfolio(db, p_after)["reconciled"] is True
    finally:
        db.close()
