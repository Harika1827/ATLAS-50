"""Agent 5: Execution Agent (executes only verified/approved proposals)."""

from sqlalchemy.orm import Session

from app.database.models import OptimizationProposal
from app.execution.execution_engine import ExecutionEngine, ExecutionOutcome


class ExecutionAgent:
    """Agent 5: Enforces authorization gate and executes simulated fills atomically."""

    name = "EXECUTION_AGENT"

    def __init__(self):
        self.engine = ExecutionEngine()

    def execute(
        self,
        db: Session,
        proposal: OptimizationProposal,
        idempotency_key: str | None = None,
    ) -> ExecutionOutcome:
        return self.engine.execute_proposal(
            db,
            proposal_id=proposal.proposal_id,
            request_idempotency_key=idempotency_key,
            actor=self.name,
        )
