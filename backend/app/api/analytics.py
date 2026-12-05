"""Executive & Operational Analytics APIs backed by live database records."""

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.api.agents import AGENT_CATALOG
from app.core.security import CurrentUser, get_current_user
from app.database.models import (
    AgentEvent,
    Client,
    ComplianceDecision,
    OptimizationProposal,
    Portfolio,
    RiskAssessment,
    Transaction,
)
from app.database.session import get_db

router = APIRouter(prefix="/analytics", tags=["Analytics"])


@router.get("/overview")
def analytics_overview(
    _user: CurrentUser = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    portfolios = db.query(Portfolio).all()
    total_portfolios = len(portfolios)
    total_initial = sum(float(p.initial_capital) for p in portfolios)
    total_value = sum(float(p.total_value) for p in portfolios)
    total_cash = sum(float(p.cash_balance) for p in portfolios)
    overall_return_pct = ((total_value - total_initial) / total_initial * 100.0) if total_initial > 0 else 0.0

    # Latest risk per client
    clients = db.query(Client).all()
    vols = []
    high_risk_count = 0
    for c in clients:
        ra = (
            db.query(RiskAssessment)
            .filter(RiskAssessment.client_id == c.id)
            .order_by(RiskAssessment.id.desc())
            .first()
        )
        if ra:
            vols.append(float(ra.volatility))
            if ra.alert_level in ("HIGH", "CRITICAL"):
                high_risk_count += 1

    avg_vol = (sum(vols) / len(vols)) if vols else 0.0
    pending_reviews = db.query(OptimizationProposal).filter(OptimizationProposal.status == "ESCALATED").count()
    approved_txs = db.query(Transaction).filter(Transaction.status == "EXECUTED").count()
    rejected_proposals = db.query(ComplianceDecision).filter(ComplianceDecision.outcome == "REJECT").count()

    recent_events = db.query(AgentEvent).order_by(AgentEvent.id.desc()).limit(10).all()

    healthy_agents = 0
    for ag in AGENT_CATALOG:
        last_ev = (
            db.query(AgentEvent)
            .filter(AgentEvent.agent_name == ag["name"])
            .order_by(AgentEvent.id.desc())
            .first()
        )
        if not last_ev or last_ev.status != "FAILED":
            healthy_agents += 1

    return {
        "total_portfolios": total_portfolios,
        "total_aum": round(total_value, 2),
        "total_initial_capital": round(total_initial, 2),
        "total_cash": round(total_cash, 2),
        "overall_return_pct": round(overall_return_pct, 2),
        "average_volatility": round(avg_vol, 6),
        "high_risk_portfolios": high_risk_count,
        "pending_compliance_reviews": pending_reviews,
        "approved_transactions": approved_txs,
        "rejected_transactions": rejected_proposals,
        "agent_health_summary": {
            "total_agents": len(AGENT_CATALOG),
            "healthy_agents": healthy_agents,
        },
        "recent_activity": [
            {
                "agent_name": e.agent_name,
                "client_id": e.client_id,
                "status": e.status,
                "latency_ms": float(e.latency_ms),
                "output_payload": e.output_payload,
                "created_at": e.created_at,
            }
            for e in recent_events
        ],
    }


@router.get("/performance")
def analytics_performance(
    _user: CurrentUser = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    clients = db.query(Client).all()
    by_tier: dict[str, dict] = {
        "CONSERVATIVE": {"count": 0, "initial": 0.0, "current": 0.0},
        "MODERATE": {"count": 0, "initial": 0.0, "current": 0.0},
        "AGGRESSIVE": {"count": 0, "initial": 0.0, "current": 0.0},
    }
    portfolio_bars = []
    for c in clients:
        p = c.portfolio
        if not p:
            continue
        init_v = float(p.initial_capital)
        cur_v = float(p.total_value)
        ret = ((cur_v - init_v) / init_v * 100.0) if init_v > 0 else 0.0
        tier = by_tier.setdefault(c.risk_category, {"count": 0, "initial": 0.0, "current": 0.0})
        tier["count"] += 1
        tier["initial"] += init_v
        tier["current"] += cur_v
        portfolio_bars.append({
            "client_id": c.id,
            "client_code": c.client_code,
            "risk_category": c.risk_category,
            "total_value": round(cur_v, 2),
            "return_pct": round(ret, 2),
        })

    tier_summary = []
    for t_name, agg in by_tier.items():
        ret_t = ((agg["current"] - agg["initial"]) / agg["initial"] * 100.0) if agg["initial"] > 0 else 0.0
        tier_summary.append({
            "risk_category": t_name,
            "count": agg["count"],
            "aum": round(agg["current"], 2),
            "return_pct": round(ret_t, 2),
        })

    return {"tier_summary": tier_summary, "portfolios": portfolio_bars}


@router.get("/agents")
def analytics_agents(
    _user: CurrentUser = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    stats = []
    for ag in AGENT_CATALOG:
        rows = db.query(AgentEvent).filter(AgentEvent.agent_name == ag["name"]).all()
        n = len(rows)
        succ = sum(1 for r in rows if r.status == "SUCCESS")
        lats = sorted(float(r.latency_ms) for r in rows)
        p50 = lats[int(0.5 * (n - 1))] if n else 0.0
        p95 = lats[int(0.95 * (n - 1))] if n else 0.0
        stats.append({
            "agent_name": ag["name"],
            "title": ag["title"],
            "total_runs": n,
            "success_rate": round((succ / n) * 100.0, 2) if n else 100.0,
            "p50_latency_ms": round(p50, 2),
            "p95_latency_ms": round(p95, 2),
        })
    return {"agents": stats}


@router.get("/compliance")
def analytics_compliance(
    _user: CurrentUser = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    decisions = db.query(ComplianceDecision).all()
    counts = {"ALLOW": 0, "REJECT": 0, "ESCALATE": 0, "PENDING": 0}
    rule_hits: dict[str, int] = {}
    for d in decisions:
        counts[d.outcome] = counts.get(d.outcome, 0) + 1
        for v in (d.violations or []):
            chk = v.get("check", "UNKNOWN")
            rule_hits[chk] = rule_hits.get(chk, 0) + 1

    return {
        "total_decisions": len(decisions),
        "outcome_counts": counts,
        "top_violations": [{"rule": k, "count": v} for k, v in sorted(rule_hits.items(), key=lambda x: -x[1])],
    }
