"""Portfolio & Optimization REST endpoints."""

from decimal import Decimal

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from app.agents.optimization_agent import PortfolioOptimizationAgent
from app.audit.audit_manager import AuditManager
from app.compliance.authorization import PreTradeAuthorizationGateway
from app.core.security import CurrentUser, get_current_user, require_roles
from app.database.models import Asset, Client, MarketPrice, OptimizationProposal, Portfolio, Transaction
from app.database.schemas import (
    HoldingResponse,
    OptimizeRequest,
    PaginatedResponse,
    PortfolioDetailResponse,
    PortfolioSummaryResponse,
    ProposalResponse,
    RebalanceRequest,
)
from app.database.session import get_db
from app.execution.execution_engine import ExecutionEngine, ExecutionError
from app.execution.reconciliation import reconcile_portfolio
from app.portfolio.metrics import compute_portfolio_weights, compute_simulated_performance_series
from app.portfolio.rebalancer import evaluate_rebalance_need

router = APIRouter(prefix="/portfolios", tags=["Portfolios & Optimization"])


def _load_market_context(db: Session):
    assets = db.query(Asset).order_by(Asset.id.asc()).all()
    price_history: dict[str, list[float]] = {}
    current_prices: dict[str, Decimal] = {}
    liquidity_scores: dict[str, float] = {}
    dates: list[str] = []

    for a in assets:
        liquidity_scores[a.symbol] = float(a.liquidity_score)
        rows = (
            db.query(MarketPrice)
            .filter(MarketPrice.asset_id == a.id)
            .order_by(MarketPrice.sim_day.asc())
            .all()
        )
        if rows:
            scen = rows[-1].scenario
            srows = [r for r in rows if r.scenario == scen]
            price_history[a.symbol] = [float(r.close_price) for r in srows]
            current_prices[a.symbol] = srows[-1].close_price
            if not dates:
                dates = [r.price_date for r in srows]
        else:
            price_history[a.symbol] = [float(a.initial_price)] * 30
            current_prices[a.symbol] = a.initial_price
    return price_history, current_prices, liquidity_scores, dates


@router.get("", response_model=PaginatedResponse)
def list_portfolios(
    limit: int = Query(default=50, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
    _user: CurrentUser = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    portfolios = db.query(Portfolio).order_by(Portfolio.client_id.asc()).all()
    items = []
    for p in portfolios:
        c = p.client
        ret_pct = round(float((p.total_value - p.initial_capital) / p.initial_capital) * 100.0, 2) if p.initial_capital > 0 else 0.0
        holdings_sum = sum((h.market_value for h in p.holdings if h.quantity > 0), Decimal("0"))
        is_reconciled = (
            abs((p.cash_balance + holdings_sum) - p.total_value) <= Decimal("0.05")
            and p.cash_balance >= Decimal("0")
            and all(h.quantity >= Decimal("0") for h in p.holdings)
        )
        items.append(
            PortfolioSummaryResponse(
                id=p.id,
                client_id=p.client_id,
                client_code=c.client_code if c else None,
                client_name=c.name if c else None,
                risk_category=c.risk_category if c else None,
                initial_capital=p.initial_capital,
                cash_balance=p.cash_balance,
                total_value=p.total_value,
                unrealized_pnl=p.unrealized_pnl,
                return_pct=ret_pct,
                last_rebalanced_day=p.last_rebalanced_day,
                version=p.version,
                reconciled=is_reconciled,
                updated_at=p.updated_at,
            )
        )
    return PaginatedResponse(items=items[offset : offset + limit], total=len(items), limit=limit, offset=offset)


@router.get("/{client_id}")
def get_portfolio_detail(
    client_id: int,
    _user: CurrentUser = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    client = db.query(Client).filter(Client.id == client_id).first()
    if not client or not client.portfolio:
        raise HTTPException(status_code=404, detail="Portfolio not found")

    p = client.portfolio
    rec = reconcile_portfolio(db, p)
    ret_pct = round(float((p.total_value - p.initial_capital) / p.initial_capital) * 100.0, 2) if p.initial_capital > 0 else 0.0
    holdings_resp = [
        HoldingResponse(
            asset_id=h.asset_id,
            symbol=h.asset.symbol,
            name=h.asset.name,
            category=h.asset.category,
            quantity=h.quantity,
            average_cost=h.average_cost,
            market_value=h.market_value,
            weight=h.weight,
            liquidity_score=h.asset.liquidity_score,
        )
        for h in p.holdings
        if h.asset and h.quantity > 0
    ]
    proposals = (
        db.query(OptimizationProposal)
        .filter(OptimizationProposal.client_id == client_id)
        .order_by(OptimizationProposal.id.desc())
        .limit(10)
        .all()
    )
    txs = (
        db.query(Transaction)
        .filter(Transaction.client_id == client_id)
        .order_by(Transaction.id.desc())
        .limit(20)
        .all()
    )

    detail = PortfolioDetailResponse(
        id=p.id,
        client_id=client.id,
        client_code=client.client_code,
        client_name=client.name,
        risk_category=client.risk_category,
        initial_capital=p.initial_capital,
        cash_balance=p.cash_balance,
        total_value=p.total_value,
        unrealized_pnl=p.unrealized_pnl,
        return_pct=ret_pct,
        last_rebalanced_day=p.last_rebalanced_day,
        version=p.version,
        reconciled=rec["reconciled"],
        updated_at=p.updated_at,
        holdings=holdings_resp,
        constraints=client.constraints,
    )
    return {
        "portfolio": detail,
        "reconciliation": rec,
        "proposals": [ProposalResponse.model_validate(pr) for pr in proposals],
        "transactions": [
            {
                "transaction_id": t.transaction_id,
                "proposal_id": t.proposal_id,
                "symbol": t.asset.symbol if t.asset else "",
                "side": t.side,
                "quantity": t.quantity,
                "execution_price": t.execution_price,
                "gross_amount": t.gross_amount,
                "transaction_cost": t.transaction_cost,
                "status": t.status,
                "executed_at": t.executed_at,
            }
            for t in txs
        ],
    }


@router.post("/{client_id}/optimize")
def optimize_client_portfolio(
    client_id: int,
    payload: OptimizeRequest,
    user: CurrentUser = Depends(require_roles("admin", "analyst")),
    db: Session = Depends(get_db),
):
    client = db.query(Client).filter(Client.id == client_id).first()
    if not client or not client.portfolio or not client.constraints:
        raise HTTPException(status_code=404, detail="Client portfolio not found")

    price_history, current_prices, liquidity_scores, _ = _load_market_context(db)
    holdings_qty = {h.asset.symbol: h.quantity for h in client.portfolio.holdings if h.asset}
    c = client.constraints
    constraints_cfg = {
        "max_single_asset_exposure": float(c.max_single_asset_exposure),
        "min_liquidity_ratio": float(c.min_liquidity_ratio),
        "max_permitted_drawdown": float(c.max_permitted_drawdown),
        "restricted_assets": c.restricted_assets or [],
        "permitted_assets": c.permitted_assets or [],
        "tx_cost_bps": float(c.tx_cost_bps),
        "target_weights": c.target_weights or {},
    }

    opt_agent = PortfolioOptimizationAgent()
    res, proposal, drift = opt_agent.propose(
        db,
        client_id=client.id,
        portfolio_cash=client.portfolio.cash_balance,
        holdings_qty=holdings_qty,
        constraints_cfg=constraints_cfg,
        price_history=price_history,
        current_prices=current_prices,
        liquidity_scores=liquidity_scores,
        objective=payload.objective,
        risk_aversion=payload.risk_aversion,
    )
    AuditManager().append_event(
        db,
        event_type="OPTIMIZATION_PROPOSAL",
        actor=f"USER:{user.username}",
        decision=res.solver_status,
        client_id=client.id,
        proposal_id=proposal.proposal_id if proposal else None,
        evidence={"objective": payload.objective, "expected_vol": res.expected_volatility},
    )
    db.commit()
    db.refresh(proposal)
    return {
        "proposal": ProposalResponse.model_validate(proposal),
        "drift": drift,
        "baseline_comparison": {
            "baseline_return": res.baseline_return,
            "baseline_volatility": res.baseline_volatility,
            "optimized_return": res.expected_return,
            "optimized_volatility": res.expected_volatility,
            "estimated_tx_cost": res.estimated_tx_cost,
        },
    }


@router.post("/{client_id}/rebalance")
def rebalance_client_portfolio(
    client_id: int,
    payload: RebalanceRequest,
    user: CurrentUser = Depends(require_roles("admin", "analyst")),
    db: Session = Depends(get_db),
):
    client = db.query(Client).filter(Client.id == client_id).first()
    if not client or not client.portfolio or not client.constraints:
        raise HTTPException(status_code=404, detail="Client portfolio not found")

    price_history, current_prices, liquidity_scores, dates = _load_market_context(db)
    holdings_qty = {h.asset.symbol: h.quantity for h in client.portfolio.holdings if h.asset}
    _, cur_weights, _ = compute_portfolio_weights(holdings_qty, current_prices, client.portfolio.cash_balance)

    c = client.constraints
    current_day = max(0, len(dates) - 1)
    rebal_check = evaluate_rebalance_need(
        current_weights=cur_weights,
        target_weights=c.target_weights or {},
        rebalance_threshold=float(c.rebalancing_threshold),
        current_day=current_day,
        last_rebalanced_day=client.portfolio.last_rebalanced_day,
        cooldown_days=5,
        force=payload.force,
    )

    if not rebal_check["should_rebalance"]:
        return {
            "status": "SKIPPED",
            "reason": rebal_check["reason"],
            "drift": rebal_check["drift"],
            "dry_run": payload.dry_run,
        }

    constraints_cfg = {
        "max_single_asset_exposure": float(c.max_single_asset_exposure),
        "min_liquidity_ratio": float(c.min_liquidity_ratio),
        "max_permitted_drawdown": float(c.max_permitted_drawdown),
        "restricted_assets": c.restricted_assets or [],
        "permitted_assets": c.permitted_assets or [],
        "tx_cost_bps": float(c.tx_cost_bps),
        "target_weights": c.target_weights or {},
    }

    opt_agent = PortfolioOptimizationAgent()
    res, proposal, drift = opt_agent.propose(
        db,
        client_id=client.id,
        portfolio_cash=client.portfolio.cash_balance,
        holdings_qty=holdings_qty,
        constraints_cfg=constraints_cfg,
        price_history=price_history,
        current_prices=current_prices,
        liquidity_scores=liquidity_scores,
        objective=payload.objective,
    )
    gateway_res, decision = PreTradeAuthorizationGateway().verify_proposal(db, proposal, persist=True)
    db.commit()

    exec_outcome = None
    if not payload.dry_run and payload.auto_execute and gateway_res.outcome == "ALLOW":
        try:
            exec_outcome = ExecutionEngine().execute_proposal(
                db, proposal.proposal_id, actor=f"REBALANCER:{user.username}"
            )
            client.portfolio.last_rebalanced_day = current_day
            db.commit()
        except ExecutionError as exc:
            return {
                "status": "BLOCKED",
                "error": exc.message,
                "proposal": ProposalResponse.model_validate(proposal),
                "compliance_outcome": gateway_res.outcome,
            }

    return {
        "status": "DRY_RUN" if payload.dry_run else gateway_res.outcome,
        "dry_run": payload.dry_run,
        "drift": drift,
        "proposal": ProposalResponse.model_validate(proposal),
        "compliance": {
            "outcome": gateway_res.outcome,
            "decision_id": decision.decision_id if decision else None,
            "violations": gateway_res.violations,
            "explanation": gateway_res.explanation,
        },
        "executed_transactions": [t.transaction_id for t in exec_outcome.transactions] if exec_outcome else [],
    }


@router.get("/{client_id}/performance")
def get_portfolio_performance(
    client_id: int,
    _user: CurrentUser = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    client = db.query(Client).filter(Client.id == client_id).first()
    if not client or not client.portfolio:
        raise HTTPException(status_code=404, detail="Client portfolio not found")

    price_history, _, _, dates = _load_market_context(db)
    holdings_float = {h.asset.symbol: float(h.quantity) for h in client.portfolio.holdings if h.asset}
    series = compute_simulated_performance_series(
        holdings_by_symbol=holdings_float,
        cash_balance=float(client.portfolio.cash_balance),
        price_history=price_history,
        dates=dates,
        initial_capital=float(client.portfolio.initial_capital),
    )
    return {"client_id": client_id, "series": series}
