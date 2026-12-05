"""Human-in-the-loop Review Workflow endpoints."""

import uuid
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.audit.audit_manager import AuditManager
from app.compliance.authorization import PreTradeAuthorizationGateway
from app.core.security import CurrentUser, get_current_user, require_roles
from app.database.models import (
    Client,
    ComplianceDecision,
    HumanReview,
    OptimizationProposal,
    RiskAssessment,
)
from app.database.schemas import HumanReviewResponse, ProposalResponse, ReviewDecisionRequest
from app.database.session import get_db
from app.execution.execution_engine import ExecutionEngine, ExecutionError

router = APIRouter(prefix="/reviews", tags=["Human Review"])


@router.get("/pending")
def list_pending_reviews(
    _user: CurrentUser = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    escalated = (
        db.query(OptimizationProposal)
        .filter(OptimizationProposal.status == "ESCALATED")
        .order_by(OptimizationProposal.id.desc())
        .all()
    )
    items = []
    for p in escalated:
        client = db.query(Client).filter(Client.id == p.client_id).first()
        dec = (
            db.query(ComplianceDecision)
            .filter(ComplianceDecision.proposal_id == p.proposal_id)
            .order_by(ComplianceDecision.id.desc())
            .first()
        )
        risk = (
            db.query(RiskAssessment)
            .filter(RiskAssessment.proposal_id == p.proposal_id)
            .order_by(RiskAssessment.id.desc())
            .first()
        )
        items.append({
            "proposal": ProposalResponse.model_validate(p),
            "client": {
                "id": client.id,
                "client_code": client.client_code,
                "name": client.name,
                "risk_category": client.risk_category,
                "restricted_assets": client.constraints.restricted_assets if client.constraints else [],
                "max_single_asset_exposure": float(client.constraints.max_single_asset_exposure) if client.constraints else None,
                "min_liquidity_ratio": float(client.constraints.min_liquidity_ratio) if client.constraints else None,
            } if client else None,
            "compliance_decision": {
                "decision_id": dec.decision_id,
                "outcome": dec.outcome,
                "policy_version": dec.policy_version,
                "violations": dec.violations,
                "explanation": dec.explanation,
            } if dec else None,
            "risk_assessment": {
                "assessment_id": risk.assessment_id,
                "volatility": float(risk.volatility),
                "var_95": float(risk.var_95),
                "max_drawdown": float(risk.max_drawdown),
                "alert_level": risk.alert_level,
            } if risk else None,
        })

    history = db.query(HumanReview).order_by(HumanReview.id.desc()).limit(50).all()
    return {
        "pending_count": len(items),
        "pending": items,
        "history": [HumanReviewResponse.model_validate(h) for h in history],
    }


@router.post("/{proposal_id}/approve")
def approve_proposal(
    proposal_id: str,
    payload: ReviewDecisionRequest,
    user: CurrentUser = Depends(require_roles("reviewer", "admin")),
    db: Session = Depends(get_db),
):
    prop = db.query(OptimizationProposal).filter(OptimizationProposal.proposal_id == proposal_id).first()
    if not prop:
        raise HTTPException(status_code=404, detail="Proposal not found")
    if prop.status in ("REJECTED", "FAILED", "EXECUTED"):
        raise HTTPException(status_code=400, detail=f"Proposal in terminal state '{prop.status}' cannot be approved.")

    # Hard constraint check: reviewer MUST NOT approve a transaction violating hard constraints
    latest_dec = (
        db.query(ComplianceDecision)
        .filter(ComplianceDecision.proposal_id == proposal_id)
        .order_by(ComplianceDecision.id.desc())
        .first()
    )
    if latest_dec and latest_dec.outcome == "REJECT":
        raise HTTPException(
            status_code=403,
            detail="Reviewer cannot override a hard Compliance Gateway REJECT decision.",
        )

    recheck, _ = PreTradeAuthorizationGateway().verify_proposal(db, prop, persist=False)
    if recheck.outcome == "REJECT":
        prop.status = "REJECTED"
        db.commit()
        raise HTTPException(
            status_code=403,
            detail={"message": "Approval blocked: proposal violates absolute hard constraint(s).", "violations": recheck.violations},
        )

    review = HumanReview(
        review_id=f"REV-{uuid.uuid4().hex[:12].upper()}",
        proposal_id=proposal_id,
        client_id=prop.client_id,
        reviewer_id=user.user_id,
        action="APPROVE",
        comment=payload.comment,
    )
    db.add(review)
    prop.status = "APPROVED"

    AuditManager().append_event(
        db,
        event_type="HUMAN_APPROVAL",
        actor=f"REVIEWER:{user.username}",
        decision="APPROVE",
        policy_version=recheck.policy_version,
        client_id=prop.client_id,
        proposal_id=proposal_id,
        evidence={"review_id": review.review_id, "comment": payload.comment},
    )
    db.commit()

    tx_ids = []
    if payload.execute_immediately:
        try:
            exec_out = ExecutionEngine().execute_proposal(db, proposal_id, actor=f"REVIEW_EXEC:{user.username}")
            tx_ids = [t.transaction_id for t in exec_out.transactions]
        except ExecutionError as exc:
            raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc

    return {
        "review": HumanReviewResponse.model_validate(review),
        "proposal_status": prop.status,
        "executed_transactions": tx_ids,
    }


@router.post("/{proposal_id}/reject")
def reject_proposal(
    proposal_id: str,
    payload: ReviewDecisionRequest,
    user: CurrentUser = Depends(require_roles("reviewer", "admin")),
    db: Session = Depends(get_db),
):
    prop = db.query(OptimizationProposal).filter(OptimizationProposal.proposal_id == proposal_id).first()
    if not prop:
        raise HTTPException(status_code=404, detail="Proposal not found")
    if prop.status == "EXECUTED":
        raise HTTPException(status_code=400, detail="Executed proposal cannot be rejected.")

    review = HumanReview(
        review_id=f"REV-{uuid.uuid4().hex[:12].upper()}",
        proposal_id=proposal_id,
        client_id=prop.client_id,
        reviewer_id=user.user_id,
        action="REJECT",
        comment=payload.comment,
    )
    db.add(review)
    prop.status = "REJECTED"

    AuditManager().append_event(
        db,
        event_type="REJECTION",
        actor=f"REVIEWER:{user.username}",
        decision="REJECT",
        client_id=prop.client_id,
        proposal_id=proposal_id,
        evidence={"review_id": review.review_id, "comment": payload.comment},
    )
    db.commit()
    return {"review": HumanReviewResponse.model_validate(review), "proposal_status": "REJECTED"}
