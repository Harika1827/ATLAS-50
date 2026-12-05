"""Multi-Agent Orchestration REST endpoints."""

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.agents.monitoring_agent import MonitoringRecoveryAgent
from app.agents.orchestrator import MultiAgentOrchestrator
from app.core.security import CurrentUser, get_current_user, require_roles
from app.database.models import AgentEvent, AgentRun, Client
from app.database.schemas import AgentRunRequest
from app.database.session import get_db

router = APIRouter(prefix="/agents", tags=["Multi-Agent AI"])

AGENT_CATALOG = [
    {
        "name": "MARKET_INTELLIGENCE_AGENT",
        "title": "Market Intelligence Agent",
        "role": "Analyzes market series, detects volatility spikes & price anomalies, classifies regimes via XGBoost.",
        "can_execute_trades": False,
    },
    {
        "name": "PORTFOLIO_OPTIMIZATION_AGENT",
        "title": "Portfolio Optimization Agent",
        "role": "Computes drift and solves CVXPY convex optimization strictly within single-client bounds.",
        "can_execute_trades": False,
    },
    {
        "name": "RISK_ASSESSMENT_AGENT",
        "title": "Risk Assessment Agent",
        "role": "Calculates empirical volatility, Sharpe, Max Drawdown, Historical VaR/CVaR, HHI & liquidity.",
        "can_execute_trades": False,
    },
    {
        "name": "COMPLIANCE_AGENT",
        "title": "Compliance Agent",
        "role": "Invokes Deterministic 12-Check Policy Gateway and explains violations; cannot override rejections.",
        "can_execute_trades": False,
    },
    {
        "name": "EXECUTION_AGENT",
        "title": "Execution Agent",
        "role": "Atomically simulates approved trades with idempotency, OCC locking, and balance reconciliation.",
        "can_execute_trades": True,
    },
    {
        "name": "MONITORING_RECOVERY_AGENT",
        "title": "Monitoring & Recovery Agent",
        "role": "Tracks worker/DB/Redis health and recovers stale/failed runs without duplicating executions.",
        "can_execute_trades": False,
    },
]


@router.get("")
def list_agents(_user: CurrentUser = Depends(get_current_user)):
    return {"agents": AGENT_CATALOG}


@router.get("/status")
def get_agent_statuses(
    _user: CurrentUser = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    statuses = []
    for ag in AGENT_CATALOG:
        events = (
            db.query(AgentEvent)
            .filter(AgentEvent.agent_name == ag["name"])
            .order_by(AgentEvent.id.desc())
            .limit(100)
            .all()
        )
        total = len(events)
        failures = sum(1 for e in events if e.status == "FAILED")
        avg_lat = round(sum(float(e.latency_ms) for e in events) / total, 2) if total else 0.0
        last_ev = events[0] if events else None
        statuses.append({
            **ag,
            "health": "DEGRADED" if (last_ev and last_ev.status == "FAILED") else "HEALTHY",
            "total_invocations": total,
            "failure_count": failures,
            "avg_latency_ms": avg_lat,
            "last_status": last_ev.status if last_ev else "IDLE",
            "last_active_at": last_ev.created_at if last_ev else None,
        })
    return {"agents": statuses}


@router.get("/activity")
def get_agent_activity(
    limit: int = Query(default=50, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
    _user: CurrentUser = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    runs = db.query(AgentRun).order_by(AgentRun.id.desc()).offset(offset).limit(limit).all()
    events = db.query(AgentEvent).order_by(AgentEvent.id.desc()).limit(limit).all()
    return {
        "runs": [
            {
                "run_id": r.run_id,
                "client_id": r.client_id,
                "trigger_type": r.trigger_type,
                "status": r.status,
                "current_node": r.current_node,
                "retry_count": r.retry_count,
                "error_message": r.error_message,
                "started_at": r.started_at,
                "completed_at": r.completed_at,
                "state_snapshot": r.state_snapshot,
            }
            for r in runs
        ],
        "events": [
            {
                "id": e.id,
                "run_id": e.run_id,
                "client_id": e.client_id,
                "agent_name": e.agent_name,
                "status": e.status,
                "latency_ms": float(e.latency_ms),
                "input_summary": e.input_summary,
                "output_payload": e.output_payload,
                "created_at": e.created_at,
            }
            for e in events
        ],
    }


@router.post("/run")
def run_orchestrator(
    payload: AgentRunRequest,
    _user: CurrentUser = Depends(require_roles("admin", "analyst")),
    db: Session = Depends(get_db),
):
    orch = MultiAgentOrchestrator()
    if payload.client_id is not None:
        res = orch.run_for_client(
            db,
            client_id=payload.client_id,
            objective=payload.objective,
            dry_run=payload.dry_run,
            auto_execute=payload.auto_execute,
            simulate_failure_node=payload.simulate_failure_node,
        )
        diag = MonitoringRecoveryAgent().run_diagnostics_and_recovery(db)
        return {"mode": "single", "result": res, "monitoring": diag}

    target_ids = payload.client_ids
    if not target_ids:
        target_ids = [c.id for c in db.query(Client).filter(Client.is_active.is_(True)).order_by(Client.id.asc()).all()]

    results = orch.run_batch(
        target_ids,
        objective=payload.objective,
        dry_run=payload.dry_run,
        auto_execute=payload.auto_execute,
    )
    diag = MonitoringRecoveryAgent().run_diagnostics_and_recovery(db)
    return {
        "mode": "concurrent_batch",
        "processed_clients": len(results),
        "results": results,
        "monitoring": diag,
    }
