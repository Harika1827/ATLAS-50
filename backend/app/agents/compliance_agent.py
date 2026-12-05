"""Agent 4: Compliance Agent (delegates authoritative decision to DeterministicPolicyEngine)."""

from sqlalchemy.orm import Session

from app.compliance.authorization import PreTradeAuthorizationGateway
from app.compliance.policy_engine import PolicyEvaluationResult
from app.database.models import ComplianceDecision, OptimizationProposal


class ComplianceAgent:
    """Agent 4: Explains deterministic compliance checks; cannot override hard rejections."""

    name = "COMPLIANCE_AGENT"

    def __init__(self):
        self.gateway = PreTradeAuthorizationGateway()

    def verify(
        self,
        db: Session,
        proposal: OptimizationProposal,
    ) -> tuple[PolicyEvaluationResult, ComplianceDecision | None]:
        return self.gateway.verify_proposal(db, proposal, persist=True)
