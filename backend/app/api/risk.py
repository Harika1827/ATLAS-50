"""Risk Intelligence REST endpoints."""

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from app.agents.risk_agent import RiskAssessmentAgent
from app.api.portfolios import _load_market_context
from app.core.security import CurrentUser, get_current_user, require_roles
from app.database.models import Client, OptimizationProposal, RiskAssessment
from app.database.schemas import RiskAnalyzeRequest, RiskAssessmentResponse
from app.database.session import get_db
from app.portfolio.metrics import compute_portfolio_weights

router = APIRouter(prefix="/risk", tags=["Risk"])


@router.post("/analyze", response_model=RiskAssessmentResponse)
def analyze_risk(
    payload: RiskAnalyzeRequest,
    _user: CurrentUser = Depends(require_roles("admin", "analyst")),
    db: Session = Depends(get_db),
):
    client = db.query(Client).filter(Client.id == payload.client_id).first()
    if not client or not client.portfolio or not client.constraints:
        raise HTTPException(status_code=404, detail="Client portfolio not found")

    price_history, current_prices, liquidity_scores, _ = _load_market_context(db)
    weights: dict[str, float]
    cash_weight = 0.02

    if payload.proposal_id:
        prop = db.query(OptimizationProposal).filter(OptimizationProposal.proposal_id == payload.proposal_id).first()
        if not prop or prop.client_id != client.id:
            raise HTTPException(status_code=404, detail="Proposal not found for this client")
        weights = prop.proposed_weights or {}
    else:
        holdings_qty = {h.asset.symbol: h.quantity for h in client.portfolio.holdings if h.asset}
        _, weights, cash_weight = compute_portfolio_weights(holdings_qty, current_prices, client.portfolio.cash_balance)

    _, record = RiskAssessmentAgent().assess(
        db,
        client_id=client.id,
        weights=weights,
        cash_weight=cash_weight,
        price_history=price_history,
        liquidity_scores=liquidity_scores,
        max_permitted_drawdown=float(client.constraints.max_permitted_drawdown),
        min_liquidity_ratio=float(client.constraints.min_liquidity_ratio),
        proposal_id=payload.proposal_id,
    )
    db.commit()
    db.refresh(record)
    return record


@router.get("/overview")
def risk_overview(
    client_id: int | None = Query(default=None),
    _user: CurrentUser = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    clients = db.query(Client).order_by(Client.id.asc()).all()
    if client_id is not None:
        clients = [c for c in clients if c.id == client_id]

    latest_per_client = []
    for c in clients:
        ra = (
            db.query(RiskAssessment)
            .filter(RiskAssessment.client_id == c.id)
            .order_by(RiskAssessment.id.desc())
            .first()
        )
        if ra:
            latest_per_client.append({
                "client_id": c.id,
                "client_code": c.client_code,
                "client_name": c.name,
                "risk_category": c.risk_category,
                "assessment_id": ra.assessment_id,
                "volatility": float(ra.volatility),
                "sharpe_ratio": float(ra.sharpe_ratio),
                "max_drawdown": float(ra.max_drawdown),
                "var_95": float(ra.var_95),
                "cvar_95": float(ra.cvar_95),
                "hhi_concentration": float(ra.hhi_concentration),
                "liquidity_ratio": float(ra.liquidity_ratio),
                "correlation_risk": float(ra.correlation_risk),
                "alert_level": ra.alert_level,
                "alerts": (ra.details or {}).get("alerts", []),
                "created_at": ra.created_at,
            })

    n = max(1, len(latest_per_client))
    return {
        "count": len(latest_per_client),
        "averages": {
            "volatility": round(sum(x["volatility"] for x in latest_per_client) / n, 6),
            "sharpe_ratio": round(sum(x["sharpe_ratio"] for x in latest_per_client) / n, 4),
            "max_drawdown": round(sum(x["max_drawdown"] for x in latest_per_client) / n, 6),
            "var_95": round(sum(x["var_95"] for x in latest_per_client) / n, 6),
            "cvar_95": round(sum(x["cvar_95"] for x in latest_per_client) / n, 6),
        },
        "items": latest_per_client,
    }


@router.get("/alerts")
def risk_alerts(
    _user: CurrentUser = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    clients = db.query(Client).all()
    alerts = []
    for c in clients:
        ra = (
            db.query(RiskAssessment)
            .filter(RiskAssessment.client_id == c.id)
            .order_by(RiskAssessment.id.desc())
            .first()
        )
        if ra and ra.alert_level in ("MEDIUM", "HIGH", "CRITICAL"):
            alerts.append({
                "client_id": c.id,
                "client_code": c.client_code,
                "client_name": c.name,
                "risk_category": c.risk_category,
                "alert_level": ra.alert_level,
                "volatility": float(ra.volatility),
                "max_drawdown": float(ra.max_drawdown),
                "var_95": float(ra.var_95),
                "messages": (ra.details or {}).get("alerts", []),
                "created_at": ra.created_at,
            })
    return {"total": len(alerts), "items": alerts}
