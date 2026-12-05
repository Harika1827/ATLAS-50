"""Audit Ledger & SHA-256 Hash-Chain Verification API."""

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.audit.audit_manager import AuditManager
from app.core.security import CurrentUser, get_current_user
from app.database.models import AuditLog
from app.database.schemas import AuditLogResponse, AuditVerifyResponse, PaginatedResponse
from app.database.session import get_db

router = APIRouter(prefix="/audit", tags=["Audit"])


@router.get("", response_model=PaginatedResponse)
def list_audit_logs(
    client_id: int | None = Query(default=None),
    event_type: str | None = Query(default=None),
    proposal_id: str | None = Query(default=None),
    limit: int = Query(default=100, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
    _user: CurrentUser = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    q = db.query(AuditLog)
    if client_id is not None:
        q = q.filter(AuditLog.client_id == client_id)
    if event_type:
        q = q.filter(AuditLog.event_type == event_type.upper())
    if proposal_id:
        q = q.filter(AuditLog.proposal_id == proposal_id)

    total = q.count()
    rows = q.order_by(AuditLog.sequence_number.desc()).offset(offset).limit(limit).all()
    return PaginatedResponse(
        items=[AuditLogResponse.model_validate(r) for r in rows],
        total=total,
        limit=limit,
        offset=offset,
    )


@router.post("/verify", response_model=AuditVerifyResponse)
def verify_audit_chain(
    _user: CurrentUser = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    result = AuditManager().verify_chain(db)
    return AuditVerifyResponse(**result)
