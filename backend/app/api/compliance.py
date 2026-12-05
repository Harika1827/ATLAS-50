"""Compliance Gateway REST endpoints."""

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from app.audit.audit_manager import AuditManager
from app.compliance.authorization import PreTradeAuthorizationGateway
from app.core.security import CurrentUser, get_current_user, require_roles
from app.database.models import ComplianceDecision, OptimizationProposal
from app.database.schemas import ComplianceDecisionResponse, ComplianceVerifyRequest, PaginatedResponse
from app.database.session import get_db

router = APIRouter(prefix="/compliance", tags=["Compliance"])


@router.post("/verify", response_model=ComplianceDecisionResponse)
def verify_proposal(
    payload: ComplianceVerifyRequest,
    user: CurrentUser = Depends(require_roles("admin", "analyst", "reviewer")),
    db: Session = Depends(get_db),
):
    prop = db.query(OptimizationProposal).filter(OptimizationProposal.proposal_id == payload.proposal_id).first()
    if not prop:
        raise HTTPException(status_code=404, detail="Optimization proposal not found")

    res, decision = PreTradeAuthorizationGateway().verify_proposal(db, prop, persist=True)
    AuditManager().append_event(
        db,
        event_type="COMPLIANCE_DECISION",
        actor=f"COMPLIANCE_GATEWAY:{user.username}",
        decision=res.outcome,
        policy_version=res.policy_version,
        client_id=prop.client_id,
        proposal_id=prop.proposal_id,
        evidence={"checks_passed": res.checks_passed, "violations": res.violations},
    )
    db.commit()
    db.refresh(decision)
    return decision


@router.get("/decisions", response_model=PaginatedResponse)
def list_decisions(
    outcome: str | None = Query(default=None),
    client_id: int | None = Query(default=None),
    limit: int = Query(default=50, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
    _user: CurrentUser = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    q = db.query(ComplianceDecision)
    if outcome:
        q = q.filter(ComplianceDecision.outcome == outcome.upper())
    if client_id is not None:
        q = q.filter(ComplianceDecision.client_id == client_id)
    total = q.count()
    rows = q.order_by(ComplianceDecision.id.desc()).offset(offset).limit(limit).all()
    return PaginatedResponse(
        items=[ComplianceDecisionResponse.model_validate(r) for r in rows],
        total=total,
        limit=limit,
        offset=offset,
    )


@router.get("/violations", response_model=PaginatedResponse)
def list_violations(
    limit: int = Query(default=50, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
    _user: CurrentUser = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    q = db.query(ComplianceDecision).filter(ComplianceDecision.outcome.in_(["REJECT", "ESCALATE"]))
    total = q.count()
    rows = q.order_by(ComplianceDecision.id.desc()).offset(offset).limit(limit).all()
    return PaginatedResponse(
        items=[ComplianceDecisionResponse.model_validate(r) for r in rows],
        total=total,
        limit=limit,
        offset=offset,
    )
