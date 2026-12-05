"""Agent 6: Monitoring and Recovery Agent."""

from typing import Any
from sqlalchemy.orm import Session

from app.services.monitoring import check_database_health, check_redis_health, get_queue_and_worker_status, record_health_event
from app.services.recovery import RecoveryService


class MonitoringRecoveryAgent:
    """Agent 6: Monitors system health and recovers stale/failed workflows without duplicating trades."""

    name = "MONITORING_RECOVERY_AGENT"

    def __init__(self):
        self.recovery = RecoveryService()

    def run_diagnostics_and_recovery(self, db: Session) -> dict[str, Any]:
        db_health = check_database_health(db)
        redis_health = check_redis_health()
        queue_stats = get_queue_and_worker_status(db)
        recovery_res = self.recovery.scan_and_recover(db)

        record_health_event(
            db,
            component="ORCHESTRATOR_WORKER",
            status="HEALTHY" if db_health["status"] == "HEALTHY" else "DEGRADED",
            latency_ms=db_health.get("latency_ms", 0.0),
            details={"redis": redis_health["status"], "queue": queue_stats, "recovery": recovery_res},
        )
        db.commit()

        return {
            "database": db_health,
            "redis": redis_health,
            "queue": queue_stats,
            "recovery": recovery_res,
        }
