"""Simulated Transaction Execution & Ledger endpoints."""

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from app.core.security import CurrentUser, get_current_user, require_roles
from app.database.models import Transaction
from app.database.schemas import ExecuteTransactionRequest, PaginatedResponse, TransactionResponse
from app.database.session import get_db
from app.execution.execution_engine import ExecutionEngine, ExecutionError

router = APIRouter(prefix="/transactions", tags=["Transactions"])


def _tx_to_schema(t: Transaction) -> TransactionResponse:
    return TransactionResponse(
        transaction_id=t.transaction_id,
        client_id=t.client_id,
        proposal_id=t.proposal_id,
        authorization_id=t.authorization_id,
        asset_id=t.asset_id,
        asset_symbol=t.asset.symbol if t.asset else None,
        side=t.side,
        quantity=t.quantity,
        execution_price=t.execution_price,
        gross_amount=t.gross_amount,
        transaction_cost=t.transaction_cost,
        net_amount=t.net_amount,
        idempotency_key=t.idempotency_key,
        status=t.status,
        executed_at=t.executed_at,
    )


@router.get("", response_model=PaginatedResponse)
def list_transactions(
    client_id: int | None = Query(default=None),
    side: str | None = Query(default=None),
    limit: int = Query(default=50, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
    _user: CurrentUser = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    q = db.query(Transaction)
    if client_id is not None:
        q = q.filter(Transaction.client_id == client_id)
    if side:
        q = q.filter(Transaction.side == side.upper())
    total = q.count()
    rows = q.order_by(Transaction.id.desc()).offset(offset).limit(limit).all()
    return PaginatedResponse(items=[_tx_to_schema(r) for r in rows], total=total, limit=limit, offset=offset)


@router.get("/{transaction_id}", response_model=TransactionResponse)
def get_transaction(
    transaction_id: str,
    _user: CurrentUser = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    tx = db.query(Transaction).filter(Transaction.transaction_id == transaction_id).first()
    if not tx:
        raise HTTPException(status_code=404, detail="Transaction not found")
    return _tx_to_schema(tx)


@router.post("/execute")
def execute_transaction(
    payload: ExecuteTransactionRequest,
    user: CurrentUser = Depends(require_roles("admin", "analyst")),
    db: Session = Depends(get_db),
):
    try:
        outcome = ExecutionEngine().execute_proposal(
            db,
            proposal_id=payload.proposal_id,
            request_idempotency_key=payload.idempotency_key,
            actor=f"EXECUTION_API:{user.username}",
        )
        return {
            "proposal_id": outcome.proposal_id,
            "client_id": outcome.client_id,
            "status": outcome.status,
            "idempotent_replay": outcome.idempotent_replay,
            "transactions": [_tx_to_schema(t) for t in outcome.transactions],
            "reconciliation": outcome.reconciliation,
        }
    except ExecutionError as exc:
        raise HTTPException(status_code=exc.status_code, detail={"error_code": exc.code, "message": exc.message}) from exc
