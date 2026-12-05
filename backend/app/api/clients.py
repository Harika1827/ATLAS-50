"""Client Profile Engine REST endpoints (strictly client-scoped)."""

from decimal import Decimal, ROUND_DOWN
from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session

from app.audit.audit_manager import AuditManager
from app.compliance.constraints import validate_weights_against_constraints
from app.core.security import CurrentUser, get_current_user, require_roles
from app.database.models import Asset, Client, ClientConstraint, Holding, MarketPrice, Portfolio
from app.database.schemas import (
    ClientCreateRequest,
    ClientResponse,
    ClientUpdateRequest,
    HoldingResponse,
    PaginatedResponse,
    PortfolioDetailResponse,
)
from app.database.session import get_db
from app.execution.reconciliation import reconcile_portfolio

router = APIRouter(prefix="/clients", tags=["Clients"])


def _client_to_response(c: Client) -> ClientResponse:
    p = c.portfolio
    ret_pct = 0.0
    if p and p.initial_capital > 0:
        ret_pct = round(float((p.total_value - p.initial_capital) / p.initial_capital) * 100.0, 2)
    return ClientResponse(
        id=c.id,
        client_code=c.client_code,
        name=c.name,
        risk_category=c.risk_category,
        investment_objective=c.investment_objective,
        investment_horizon_months=c.investment_horizon_months,
        is_active=c.is_active,
        created_at=c.created_at,
        constraints=c.constraints,
        portfolio_value=p.total_value if p else None,
        cash_balance=p.cash_balance if p else None,
        return_pct=ret_pct if p else None,
    )


@router.get("", response_model=PaginatedResponse)
def list_clients(
    risk_category: str | None = Query(default=None),
    search: str | None = Query(default=None),
    min_return_pct: float | None = Query(default=None),
    sort_by: str = Query(default="id"),
    sort_dir: str = Query(default="asc"),
    limit: int = Query(default=50, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
    _user: CurrentUser = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    q = db.query(Client)
    if risk_category:
        q = q.filter(Client.risk_category == risk_category.upper())
    if search:
        like = f"%{search.strip()}%"
        q = q.filter((Client.name.ilike(like)) | (Client.client_code.ilike(like)))

    clients = [_client_to_response(c) for c in q.all()]
    if min_return_pct is not None:
        clients = [c for c in clients if (c.return_pct or 0.0) >= min_return_pct]

    reverse = sort_dir.lower() == "desc"
    if sort_by == "portfolio_value":
        clients.sort(key=lambda x: float(x.portfolio_value or 0), reverse=reverse)
    elif sort_by == "return_pct":
        clients.sort(key=lambda x: float(x.return_pct or 0), reverse=reverse)
    elif sort_by == "name":
        clients.sort(key=lambda x: x.name, reverse=reverse)
    else:
        clients.sort(key=lambda x: x.id, reverse=reverse)

    total = len(clients)
    return PaginatedResponse(items=clients[offset : offset + limit], total=total, limit=limit, offset=offset)


@router.post("", response_model=ClientResponse, status_code=status.HTTP_201_CREATED)
def create_client(
    payload: ClientCreateRequest,
    user: CurrentUser = Depends(require_roles("admin")),
    db: Session = Depends(get_db),
):
    if db.query(Client).filter(Client.client_code == payload.client_code).first():
        raise HTTPException(status_code=409, detail=f"Client code '{payload.client_code}' already exists.")

    assets = {a.symbol: a for a in db.query(Asset).all()}
    liq_scores = {s: float(a.liquidity_score) for s, a in assets.items()}

    # Validate target_weights satisfy constraints before creating
    c_dict = payload.constraints.model_dump()
    if c_dict.get("target_weights"):
        violations = validate_weights_against_constraints(
            c_dict["target_weights"], c_dict, liq_scores, cash_weight=0.0
        )
        if violations:
            raise HTTPException(status_code=400, detail={"message": "Initial weights violate client constraints", "violations": violations})

    client = Client(
        client_code=payload.client_code,
        name=payload.name,
        risk_category=payload.risk_category,
        investment_objective=payload.investment_objective,
        investment_horizon_months=payload.investment_horizon_months,
        is_active=True,
    )
    db.add(client)
    db.flush()

    constraint = ClientConstraint(client_id=client.id, **c_dict)
    db.add(constraint)

    initial_cap = payload.initial_capital
    portfolio = Portfolio(
        client_id=client.id,
        initial_capital=initial_cap,
        cash_balance=initial_cap,
        total_value=initial_cap,
        unrealized_pnl=Decimal("0"),
        last_rebalanced_day=0,
        version=1,
    )
    db.add(portfolio)
    db.flush()

    if c_dict.get("target_weights"):
        investable = initial_cap * Decimal("0.96")
        spent = Decimal("0")
        for sym, w in c_dict["target_weights"].items():
            if sym not in assets or w <= 0:
                continue
            asset = assets[sym]
            latest = (
                db.query(MarketPrice)
                .filter(MarketPrice.asset_id == asset.id)
                .order_by(MarketPrice.sim_day.desc())
                .first()
            )
            px = latest.close_price if latest else asset.initial_price
            qty = ((investable * Decimal(str(w))) / px).quantize(Decimal("0.0001"), rounding=ROUND_DOWN)
            val = (qty * px).quantize(Decimal("0.000001"))
            spent += val
            db.add(
                Holding(
                    portfolio_id=portfolio.id,
                    asset_id=asset.id,
                    quantity=qty,
                    average_cost=px,
                    market_value=val,
                    weight=(val / initial_cap).quantize(Decimal("0.000001")),
                    version=1,
                )
            )
        portfolio.cash_balance = (initial_cap - spent).quantize(Decimal("0.000001"))
        portfolio.total_value = (portfolio.cash_balance + spent).quantize(Decimal("0.000001"))

    AuditManager().append_event(
        db,
        event_type="CLIENT_PROFILE_CREATED",
        actor=f"USER:{user.username}",
        decision="CREATED",
        client_id=client.id,
        evidence={"client_code": client.client_code, "risk_category": client.risk_category},
    )
    db.commit()
    db.refresh(client)
    return _client_to_response(client)


@router.get("/{client_id}", response_model=ClientResponse)
def get_client(
    client_id: int,
    _user: CurrentUser = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    client = db.query(Client).filter(Client.id == client_id).first()
    if not client:
        raise HTTPException(status_code=404, detail="Client not found")
    return _client_to_response(client)


@router.put("/{client_id}", response_model=ClientResponse)
def update_client(
    client_id: int,
    payload: ClientUpdateRequest,
    user: CurrentUser = Depends(require_roles("admin")),
    db: Session = Depends(get_db),
):
    client = db.query(Client).filter(Client.id == client_id).first()
    if not client:
        raise HTTPException(status_code=404, detail="Client not found")

    if payload.constraints is not None and client.constraints is not None:
        c_dict = payload.constraints.model_dump()
        if c_dict.get("target_weights"):
            liq_scores = {a.symbol: float(a.liquidity_score) for a in db.query(Asset).all()}
            violations = validate_weights_against_constraints(
                c_dict["target_weights"], c_dict, liq_scores, cash_weight=0.0
            )
            if violations:
                raise HTTPException(
                    status_code=400,
                    detail={"message": "Updated target weights violate client constraints", "violations": violations},
                )
        for k, v in c_dict.items():
            setattr(client.constraints, k, v)

    if payload.name is not None:
        client.name = payload.name
    if payload.risk_category is not None:
        client.risk_category = payload.risk_category
    if payload.investment_objective is not None:
        client.investment_objective = payload.investment_objective
    if payload.investment_horizon_months is not None:
        client.investment_horizon_months = payload.investment_horizon_months

    AuditManager().append_event(
        db,
        event_type="CLIENT_PROFILE_UPDATED",
        actor=f"USER:{user.username}",
        decision="UPDATED",
        client_id=client.id,
        evidence={"client_code": client.client_code, "risk_category": client.risk_category},
    )
    db.commit()
    db.refresh(client)
    return _client_to_response(client)


@router.get("/{client_id}/portfolio", response_model=PortfolioDetailResponse)
def get_client_portfolio(
    client_id: int,
    _user: CurrentUser = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    # Strictly scoped query to client_id only
    client = db.query(Client).filter(Client.id == client_id).first()
    if not client or not client.portfolio:
        raise HTTPException(status_code=404, detail="Client portfolio not found")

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

    return PortfolioDetailResponse(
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
