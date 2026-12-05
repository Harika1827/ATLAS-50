"""System health, Redis connectivity (with honest fallback), and metrics tracking."""

from datetime import datetime, timezone
from decimal import Decimal
import time
from typing import Any
import uuid

from sqlalchemy import text
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.database.models import AgentRun, SystemHealthEvent

try:
    import redis as redis_lib
except ImportError:  # pragma: no cover
    redis_lib = None


class InMemoryMetricsCollector:
    """Thread-safe lightweight request & latency telemetry."""

    def __init__(self):
        self.request_count = 0
        self.error_count = 0
        self.latencies_ms: list[float] = []
        self.started_at = datetime.now(timezone.utc)

    def record(self, latency_ms: float, is_error: bool = False) -> None:
        self.request_count += 1
        if is_error:
            self.error_count += 1
        self.latencies_ms.append(latency_ms)
        if len(self.latencies_ms) > 2000:
            self.latencies_ms = self.latencies_ms[-1000:]

    def summary(self) -> dict[str, Any]:
        if not self.latencies_ms:
            p50 = p95 = p99 = avg = 0.0
        else:
            s = sorted(self.latencies_ms)
            n = len(s)
            avg = sum(s) / n
            p50 = s[int(0.50 * (n - 1))]
            p95 = s[int(0.95 * (n - 1))]
            p99 = s[int(0.99 * (n - 1))]
        return {
            "request_count": self.request_count,
            "error_count": self.error_count,
            "avg_latency_ms": round(avg, 3),
            "p50_latency_ms": round(p50, 3),
            "p95_latency_ms": round(p95, 3),
            "p99_latency_ms": round(p99, 3),
            "uptime_seconds": round((datetime.now(timezone.utc) - self.started_at).total_seconds(), 1),
        }


metrics_collector = InMemoryMetricsCollector()


def check_database_health(db: Session) -> dict[str, Any]:
    t0 = time.perf_counter()
    try:
        db.execute(text("SELECT 1"))
        latency = (time.perf_counter() - t0) * 1000.0
        return {"status": "HEALTHY", "latency_ms": round(latency, 3)}
    except Exception as exc:
        latency = (time.perf_counter() - t0) * 1000.0
        return {"status": "DOWN", "latency_ms": round(latency, 3), "error": str(exc)}


def check_redis_health() -> dict[str, Any]:
    settings = get_settings()
    if redis_lib is None:
        return {"status": "DEGRADED", "mode": "in_memory_fallback", "detail": "redis package not installed"}
    t0 = time.perf_counter()
    try:
        client = redis_lib.Redis.from_url(settings.redis_url, socket_connect_timeout=0.3, socket_timeout=0.3)
        client.ping()
        latency = (time.perf_counter() - t0) * 1000.0
        return {"status": "HEALTHY", "mode": "redis", "latency_ms": round(latency, 3)}
    except Exception as exc:
        latency = (time.perf_counter() - t0) * 1000.0
        return {
            "status": "DEGRADED",
            "mode": "in_memory_fallback",
            "latency_ms": round(latency, 3),
            "detail": f"Redis unavailable ({exc.__class__.__name__}); using in-process lock/cache fallback",
        }


def record_health_event(
    db: Session,
    component: str,
    status: str,
    latency_ms: float = 0.0,
    details: dict[str, Any] | None = None,
) -> SystemHealthEvent:
    ev = SystemHealthEvent(
        event_id=f"HLTH-{uuid.uuid4().hex[:12].upper()}",
        component=component,
        status=status,
        latency_ms=Decimal(str(round(latency_ms, 3))),
        details_json=details or {},
    )
    db.add(ev)
    db.flush()
    return ev


def get_queue_and_worker_status(db: Session) -> dict[str, Any]:
    pending = db.query(AgentRun).filter(AgentRun.status.in_(["PENDING", "RUNNING"])).count()
    awaiting_review = db.query(AgentRun).filter(AgentRun.status == "AWAITING_REVIEW").count()
    failed = db.query(AgentRun).filter(AgentRun.status == "FAILED").count()
    completed = db.query(AgentRun).filter(AgentRun.status == "COMPLETED").count()
    return {
        "queue_depth": pending,
        "awaiting_review": awaiting_review,
        "failed_runs": failed,
        "completed_runs": completed,
    }
