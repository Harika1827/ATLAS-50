"""Stale/failed workflow recovery service ensuring zero duplicate executions."""

from datetime import datetime, timedelta, timezone
from typing import Any

from sqlalchemy.orm import Session

from app.audit.audit_manager import AuditManager
from app.database.models import AgentRun, OptimizationProposal, Transaction


class RecoveryService:
    """Identifies stale or failed agent runs and safely recovers non-executed steps."""

    def __init__(self, stale_minutes: int = 30, max_retries: int = 2):
        self.stale_minutes = stale_minutes
        self.max_retries = max_retries
        self.audit = AuditManager()

    def scan_and_recover(self, db: Session) -> dict[str, Any]:
        cutoff = datetime.now(timezone.utc) - timedelta(minutes=self.stale_minutes)
        stale_runs = (
            db.query(AgentRun)
            .filter(AgentRun.status.in_(["RUNNING", "PENDING"]))
            .all()
        )
        failed_runs = (
            db.query(AgentRun)
            .filter(AgentRun.status == "FAILED", AgentRun.retry_count < self.max_retries)
            .all()
        )

        recovered: list[str] = []
        escalated: list[str] = []

        for run in stale_runs:
            started = run.started_at
            if started.tzinfo is None:
                started = started.replace(tzinfo=timezone.utc)
            if started < cutoff:
                run.status = "FAILED"
                run.error_message = "Marked stale by Monitoring & Recovery Agent"
                self.audit.append_event(
                    db,
                    event_type="RECOVERY_ACTION",
                    actor="MONITORING_RECOVERY_AGENT",
                    decision="MARKED_STALE",
                    client_id=run.client_id,
                    evidence={"run_id": run.run_id, "current_node": run.current_node},
                )
                escalated.append(run.run_id)

        for run in failed_runs:
            # Never auto-retry if a transaction already executed for this run's proposal
            proposal_id = (run.state_snapshot or {}).get("proposal_id")
            if proposal_id:
                existing_tx = (
                    db.query(Transaction)
                    .filter(Transaction.proposal_id == proposal_id, Transaction.status == "EXECUTED")
                    .first()
                )
                if existing_tx:
                    run.status = "COMPLETED"
                    run.completed_at = datetime.now(timezone.utc)
                    recovered.append(run.run_id)
                    continue

                prop = (
                    db.query(OptimizationProposal)
                    .filter(OptimizationProposal.proposal_id == proposal_id)
                    .first()
                )
                if prop and prop.status == "EXECUTED":
                    run.status = "COMPLETED"
                    recovered.append(run.run_id)
                    continue

            run.retry_count += 1
            run.status = "RECOVERABLE"
            self.audit.append_event(
                db,
                event_type="RECOVERY_ACTION",
                actor="MONITORING_RECOVERY_AGENT",
                decision="ELIGIBLE_FOR_SAFE_RETRY",
                client_id=run.client_id,
                proposal_id=proposal_id,
                evidence={"run_id": run.run_id, "retry_count": run.retry_count},
            )
            recovered.append(run.run_id)

        db.commit()
        return {
            "stale_marked": len(escalated),
            "recoverable_marked": len(recovered),
            "escalated_runs": escalated,
            "recovered_runs": recovered,
        }
