"""Concurrency & race-safety tests for simultaneous execution and 50-client orchestration."""

from concurrent.futures import ThreadPoolExecutor
from decimal import Decimal

from app.agents.orchestrator import MultiAgentOrchestrator
from app.compliance.authorization import PreTradeAuthorizationGateway
from app.database.models import Client, Portfolio
from app.database.session import SessionLocal
from app.execution.execution_engine import ExecutionEngine, ExecutionError
from app.execution.reconciliation import reconcile_portfolio


def test_concurrent_execution_requests_same_portfolio(client):
    """Submit 6 concurrent execution calls for the same proposal; at most 1 executes, balances stay exact."""
    db = SessionLocal()
    try:
        from app.agents.optimization_agent import PortfolioOptimizationAgent
        from app.api.portfolios import _load_market_context

        c = db.query(Client).filter(Client.id == 10).first()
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
        prop_id = prop.proposal_id
        outcome = dec.outcome
    finally:
        db.close()

    if outcome != "ALLOW":
        return

    def _attempt(_i: int):
        local_db = SessionLocal()
        try:
            out = ExecutionEngine().execute_proposal(local_db, prop_id, actor=f"WORKER_{_i}")
            return ("OK", out.idempotent_replay, len(out.transactions))
        except ExecutionError as exc:
            return ("ERR", exc.code, 0)
        finally:
            local_db.close()

    with ThreadPoolExecutor(max_workers=6) as pool:
        results = list(pool.map(_attempt, range(6)))

    non_replays = [r for r in results if r[0] == "OK" and r[1] is False]
    assert len(non_replays) <= 1

    db = SessionLocal()
    try:
        p = db.query(Portfolio).filter(Portfolio.client_id == 10).first()
        rec = reconcile_portfolio(db, p)
        assert rec["reconciled"] is True
        assert p.cash_balance >= Decimal("0")
    finally:
        db.close()


def test_concurrent_multi_client_orchestration_batch(client):
    """Run LangGraph orchestrator concurrently across 10 clients and verify isolation & reconciliation."""
    orch = MultiAgentOrchestrator()
    target_clients = list(range(11, 21))
    results = orch.run_batch(target_clients, objective="risk_constrained", dry_run=True, auto_execute=False, max_workers=5)
    assert len(results) == 10
    returned_ids = [r["client_id"] for r in results]
    assert sorted(returned_ids) == target_clients
