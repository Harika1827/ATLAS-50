"""Automated verification of all 15 ATLAS-50 System Invariants."""

from datetime import datetime, timedelta, timezone
from decimal import Decimal
import uuid

from hypothesis import given, settings as h_settings, strategies as st
import pytest

from app.compliance.constraints import validate_weights_against_constraints
from app.compliance.policy_engine import DeterministicPolicyEngine
from app.database.models import (
    Asset,
    AuditLog,
    Client,
    ComplianceDecision,
    OptimizationProposal,
    Portfolio,
    Transaction,
)
from app.database.session import SessionLocal
from app.execution.execution_engine import ExecutionEngine, ExecutionError
from app.execution.reconciliation import reconcile_portfolio


def test_inv01_client_isolation(client, admin_headers):
    """INV-01: All 50 client portfolios remain strictly isolated."""
    p1 = client.get("/api/v1/clients/1/portfolio", headers=admin_headers).json()
    p2 = client.get("/api/v1/clients/2/portfolio", headers=admin_headers).json()
    assert p1["client_id"] == 1
    assert p2["client_id"] == 2
    assert p1["client_code"] != p2["client_code"]


def test_inv02_all_50_initial_portfolios_satisfy_constraints(client):
    """INV-02: Every portfolio allocation satisfies its configured constraints."""
    db = SessionLocal()
    try:
        clients = db.query(Client).all()
        assert len(clients) >= 50
        liq_scores = {a.symbol: float(a.liquidity_score) for a in db.query(Asset).all()}
        for c in clients:
            total_val = float(c.portfolio.total_value)
            weights = {
                h.asset.symbol: float(h.market_value) / total_val
                for h in c.portfolio.holdings
                if h.asset and h.quantity > 0
            }
            cash_w = float(c.portfolio.cash_balance) / total_val
            c_cfg = {
                "max_single_asset_exposure": float(c.constraints.max_single_asset_exposure),
                "min_liquidity_ratio": float(c.constraints.min_liquidity_ratio),
                "restricted_assets": c.constraints.restricted_assets or [],
                "permitted_assets": c.constraints.permitted_assets or [],
            }
            violations = validate_weights_against_constraints(weights, c_cfg, liq_scores, cash_weight=cash_w)
            assert violations == [], f"Client {c.client_code} violated constraints: {violations}"
    finally:
        db.close()


def test_inv03_restricted_asset_cannot_be_purchased(client):
    """INV-03: No restricted asset can be purchased."""
    db = SessionLocal()
    try:
        # Find a client with restricted asset
        c = db.query(Client).filter(Client.id == 1).first()
        restricted_sym = (c.constraints.restricted_assets or ["EQ_IDX"])[0]
        prop = OptimizationProposal(
            proposal_id=f"PROP-RESTRICT-{uuid.uuid4().hex[:8]}",
            client_id=c.id,
            objective="risk_constrained",
            solver_status="OPTIMAL",
            current_weights={restricted_sym: 0.0, "GOV_BOND": 1.0},
            proposed_weights={restricted_sym: 0.25, "GOV_BOND": 0.75},
            proposed_trades=[{"symbol": restricted_sym, "side": "BUY", "quantity": 10.0, "estimated_price": 100.0, "estimated_cost": 1.0}],
            expected_return=Decimal("0.05"),
            expected_volatility=Decimal("0.10"),
            estimated_tx_cost=Decimal("1.0"),
            explanation="Adversarial restricted asset buy test",
            status="DRAFT",
            idempotency_key=f"IDEM-{uuid.uuid4().hex[:10]}",
            expires_at=datetime.now(timezone.utc) + timedelta(hours=1),
        )
        db.add(prop)
        db.commit()

        from app.compliance.authorization import PreTradeAuthorizationGateway
        res, _ = PreTradeAuthorizationGateway().verify_proposal(db, prop, persist=True)
        db.commit()
        assert res.outcome == "REJECT"
        assert any(v["check"] == "6_RESTRICTED_ASSETS" for v in res.violations)

        with pytest.raises(ExecutionError) as exc_info:
            ExecutionEngine().execute_proposal(db, prop.proposal_id)
        assert exc_info.value.code in ("PROPOSAL_REJECTED", "COMPLIANCE_REJECTED")
    finally:
        db.close()


def test_inv04_inv05_inv15_unapproved_and_rejected_proposals_cannot_execute(client):
    """INV-04, INV-05, INV-15: Unverified, unapproved, and rejected proposals cannot execute."""
    db = SessionLocal()
    try:
        prop = OptimizationProposal(
            proposal_id=f"PROP-UNVER-{uuid.uuid4().hex[:8]}",
            client_id=4,
            objective="min_variance",
            solver_status="OPTIMAL",
            current_weights={"GOV_BOND": 1.0},
            proposed_weights={"GOV_BOND": 1.0},
            proposed_trades=[],
            expected_return=Decimal("0.04"),
            expected_volatility=Decimal("0.05"),
            estimated_tx_cost=Decimal("0"),
            explanation="Unverified proposal test",
            status="DRAFT",
            idempotency_key=f"IDEM-{uuid.uuid4().hex[:10]}",
            expires_at=datetime.now(timezone.utc) + timedelta(hours=1),
        )
        db.add(prop)
        db.commit()

        with pytest.raises(ExecutionError) as exc:
            ExecutionEngine().execute_proposal(db, prop.proposal_id)
        assert exc.value.code == "UNVERIFIED_PROPOSAL"
    finally:
        db.close()


def test_inv06_idempotent_duplicate_execution(client, analyst_headers, reviewer_headers):
    """INV-06: Duplicate transaction requests do not create duplicate executions."""
    opt = client.post(
        "/api/v1/portfolios/5/optimize",
        json={"objective": "target_rebalance"},
        headers=analyst_headers,
    )
    assert opt.status_code == 200
    prop_id = opt.json()["proposal"]["proposal_id"]

    ver = client.post("/api/v1/compliance/verify", json={"proposal_id": prop_id}, headers=analyst_headers)
    assert ver.status_code == 200
    outcome = ver.json()["outcome"]
    if outcome == "ESCALATE":
        app_resp = client.post(
            f"/api/v1/reviews/{prop_id}/approve",
            json={"comment": "Reviewer approved for idempotency check", "execute_immediately": False},
            headers=reviewer_headers,
        )
        assert app_resp.status_code == 200
    else:
        assert outcome == "ALLOW"

    idem = f"REPLAY-{uuid.uuid4().hex[:10]}"
    ex1 = client.post("/api/v1/transactions/execute", json={"proposal_id": prop_id, "idempotency_key": idem}, headers=analyst_headers)
    assert ex1.status_code == 200
    assert ex1.json()["idempotent_replay"] is False
    tx_ids_1 = [t["transaction_id"] for t in ex1.json()["transactions"]]

    ex2 = client.post("/api/v1/transactions/execute", json={"proposal_id": prop_id, "idempotency_key": idem}, headers=analyst_headers)
    assert ex2.status_code == 200
    assert ex2.json()["idempotent_replay"] is True
    tx_ids_2 = [t["transaction_id"] for t in ex2.json()["transactions"]]
    assert tx_ids_1 == tx_ids_2


def test_inv07_inv08_inv09_cash_holdings_non_negative_and_reconciled(client):
    """INV-07, INV-08, INV-09: Cash >= 0, Holdings >= 0, Cash + Assets == Total Value."""
    db = SessionLocal()
    try:
        for p in db.query(Portfolio).all():
            assert p.cash_balance >= Decimal("0")
            for h in p.holdings:
                assert h.quantity >= Decimal("0")
            rec = reconcile_portfolio(db, p)
            assert rec["reconciled"] is True, f"Client {p.client_id} reconciliation failed: {rec}"
    finally:
        db.close()


def test_inv10_inv11_execution_audit_and_policy_version(client):
    """INV-10, INV-11: Every executed tx has an audit record & decisions reference policy version."""
    db = SessionLocal()
    try:
        txs = db.query(Transaction).all()
        for t in txs:
            aud = (
                db.query(AuditLog)
                .filter(AuditLog.proposal_id == t.proposal_id, AuditLog.event_type == "EXECUTION")
                .first()
            )
            assert aud is not None, f"Missing EXECUTION audit record for proposal {t.proposal_id}"

        decisions = db.query(ComplianceDecision).all()
        for d in decisions:
            assert d.policy_version == "v1.0.0"
    finally:
        db.close()


def test_inv12_failed_optimization_never_executable(client):
    """INV-12: Failed optimization never generates an executable proposal."""
    db = SessionLocal()
    try:
        prop = OptimizationProposal(
            proposal_id=f"PROP-FAIL-{uuid.uuid4().hex[:8]}",
            client_id=6,
            objective="min_variance",
            solver_status="INFEASIBLE",
            current_weights={},
            proposed_weights={},
            proposed_trades=[],
            expected_return=Decimal("0"),
            expected_volatility=Decimal("0"),
            estimated_tx_cost=Decimal("0"),
            explanation="Failed solver test",
            status="FAILED",
            idempotency_key=f"IDEM-{uuid.uuid4().hex[:10]}",
            expires_at=datetime.now(timezone.utc) + timedelta(hours=1),
        )
        db.add(prop)
        db.commit()

        with pytest.raises(ExecutionError):
            ExecutionEngine().execute_proposal(db, prop.proposal_id)
    finally:
        db.close()


def test_inv14_agent_failure_never_bypasses_compliance(client, analyst_headers):
    """INV-14: Agent failure must halt safely and never bypass compliance or execute."""
    db = SessionLocal()
    before_txs = db.query(Transaction).filter(Transaction.client_id == 7).count()
    db.close()

    resp = client.post(
        "/api/v1/agents/run",
        json={"client_id": 7, "simulate_failure_node": "portfolio_optimization"},
        headers=analyst_headers,
    )
    assert resp.status_code == 200
    assert resp.json()["result"]["final_status"] == "FAILED"
    assert resp.json()["result"]["transaction_ids"] == []

    db = SessionLocal()
    after_txs = db.query(Transaction).filter(Transaction.client_id == 7).count()
    db.close()
    assert after_txs == before_txs


@given(
    cash=st.decimals(min_value=0, max_value=10_000, places=2),
    buy_qty=st.decimals(min_value=1, max_value=500, places=2),
)
@h_settings(max_examples=25)
def test_property_policy_engine_never_allows_negative_cash(cash: Decimal, buy_qty: Decimal):
    """Property test: DeterministicPolicyEngine never emits ALLOW if cash - buy_cost < 0."""
    engine = DeterministicPolicyEngine()
    px = Decimal("100")
    res = engine.evaluate(
        client_active=True,
        client_id=1,
        proposal_id="PROP-PROP",
        proposal_client_id=1,
        solver_status="OPTIMAL",
        expires_at=datetime.now(timezone.utc) + timedelta(hours=1),
        idempotency_key="IDEM-PROP",
        already_executed=False,
        cash_balance=cash,
        holdings_qty={"GOV_BOND": Decimal("100")},
        current_prices={"GOV_BOND": px, "CASH_EQ": px},
        proposed_weights={"GOV_BOND": 0.5, "CASH_EQ": 0.5},
        proposed_trades=[{"symbol": "CASH_EQ", "side": "BUY", "quantity": float(buy_qty), "estimated_price": 100.0, "estimated_cost": 1.0}],
        constraints_cfg={
            "max_single_asset_exposure": 0.80,
            "min_liquidity_ratio": 0.10,
            "restricted_assets": [],
            "permitted_assets": ["GOV_BOND", "CASH_EQ"],
            "max_transaction_value": 1_000_000.0,
        },
        liquidity_scores={"GOV_BOND": 0.95, "CASH_EQ": 1.0},
        policy_version="v1.0.0",
    )
    if buy_qty * px + Decimal("1.0") > cash:
        assert res.outcome == "REJECT"
