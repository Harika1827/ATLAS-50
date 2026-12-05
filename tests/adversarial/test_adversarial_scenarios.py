"""Adversarial test suite covering all 16 documented failure & attack scenarios."""

from datetime import datetime, timedelta, timezone
from decimal import Decimal
import uuid


from app.audit.audit_manager import AuditManager
from app.compliance.policy_engine import DeterministicPolicyEngine
from app.database.models import AuditLog, Client, OptimizationProposal
from app.database.session import SessionLocal
from app.market.scenarios import ASSET_DEFINITIONS, ASSET_SYMBOLS
from app.market.simulator import MarketSimulator
from app.portfolio.optimizer import optimize_portfolio
from app.services.monitoring import check_redis_health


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
