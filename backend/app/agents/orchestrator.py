"""LangGraph Multi-Agent Orchestrator for ATLAS-50.

Workflow Graph:
    [market_intelligence] -> [portfolio_optimization] -> [risk_assessment]
        -> [compliance_verification]
        -> (ALLOW + auto_execute) -> [execution] -> [audit_and_monitor]
        -> (ESCALATE)             -> [human_review_wait] -> [audit_and_monitor]
        -> (REJECT / FAILED)      -> [rejection_handler] -> [audit_and_monitor]
"""

from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone
import time
from typing import Any, TypedDict
import uuid

from langgraph.graph import END, StateGraph
from sqlalchemy.orm import Session

from app.agents.compliance_agent import ComplianceAgent
from app.agents.execution_agent import ExecutionAgent
from app.agents.market_agent import MarketIntelligenceAgent
from app.agents.monitoring_agent import MonitoringRecoveryAgent
from app.agents.optimization_agent import PortfolioOptimizationAgent
from app.agents.risk_agent import RiskAssessmentAgent
from app.audit.audit_manager import AuditManager
from app.database.models import AgentEvent, AgentRun, Asset, Client, MarketPrice, OptimizationProposal
from app.database.session import SessionLocal
from app.execution.execution_engine import ExecutionError


class OrchestratorState(TypedDict, total=False):
    run_id: str
    client_id: int
    objective: str
    dry_run: bool
    auto_execute: bool
    simulate_failure_node: str | None
    timeout_seconds: float
    market_regime: str
    market_summary: dict[str, Any]
    proposal_id: str | None
    optimization_success: bool
    risk_alert_level: str
    assessment_id: str | None
    compliance_outcome: str
    compliance_decision_id: str | None
    execution_status: str
    transaction_ids: list[str]
    final_status: str
    error: str | None


def _load_client_scoped_inputs(db: Session, client_id: int) -> dict[str, Any]:
    """Load strictly single-client portfolio, constraints, and market series."""
    client = db.query(Client).filter(Client.id == client_id).first()
    if not client or not client.portfolio or not client.constraints:
        raise ValueError(f"Client {client_id} or portfolio/constraints missing.")

    assets = db.query(Asset).all()
    price_history: dict[str, list[float]] = {}
    current_prices: dict[str, Any] = {}
    liquidity_scores: dict[str, float] = {}

    for a in assets:
        liquidity_scores[a.symbol] = float(a.liquidity_score)
        rows = (
            db.query(MarketPrice)
            .filter(MarketPrice.asset_id == a.id)
            .order_by(MarketPrice.sim_day.asc(), MarketPrice.id.asc())
            .all()
        )
        if rows:
            # Use the active/latest scenario rows
            latest_scen = rows[-1].scenario
            scen_rows = [r for r in rows if r.scenario == latest_scen]
            price_history[a.symbol] = [float(r.close_price) for r in scen_rows]
            current_prices[a.symbol] = scen_rows[-1].close_price
        else:
            price_history[a.symbol] = [float(a.initial_price)] * 30
            current_prices[a.symbol] = a.initial_price

    holdings_qty = {
        h.asset.symbol: h.quantity for h in client.portfolio.holdings if h.asset is not None
    }
    c = client.constraints
    constraints_cfg = {
        "max_single_asset_exposure": float(c.max_single_asset_exposure),
        "min_liquidity_ratio": float(c.min_liquidity_ratio),
        "max_permitted_drawdown": float(c.max_permitted_drawdown),
        "restricted_assets": c.restricted_assets or [],
        "permitted_assets": c.permitted_assets or [],
        "tx_cost_bps": float(c.tx_cost_bps),
        "rebalancing_threshold": float(c.rebalancing_threshold),
        "max_transaction_value": float(c.max_transaction_value),
        "target_weights": c.target_weights or {},
    }
    risk_aversion = {"CONSERVATIVE": 5.0, "MODERATE": 2.5, "AGGRESSIVE": 1.2}.get(client.risk_category, 2.5)

    return {
        "client": client,
        "portfolio": client.portfolio,
        "holdings_qty": holdings_qty,
        "constraints_cfg": constraints_cfg,
        "risk_aversion": risk_aversion,
        "price_history": price_history,
        "current_prices": current_prices,
        "liquidity_scores": liquidity_scores,
    }


class MultiAgentOrchestrator:
    """Explicit LangGraph-driven orchestration across all 6 specialized agents."""

    def __init__(self, timeout_seconds: float = 15.0):
        self.timeout_seconds = timeout_seconds
        self.market_agent = MarketIntelligenceAgent()
        self.opt_agent = PortfolioOptimizationAgent()
        self.risk_agent = RiskAssessmentAgent()
        self.compliance_agent = ComplianceAgent()
        self.exec_agent = ExecutionAgent()
        self.monitor_agent = MonitoringRecoveryAgent()
        self.audit = AuditManager()

    def _record_event(
        self,
        db: Session,
        *,
        run_id: str,
        client_id: int,
        agent_name: str,
        status: str,
        latency_ms: float,
        input_summary: dict[str, Any],
        output_payload: dict[str, Any],
    ) -> None:
        ev = AgentEvent(
            run_id=run_id,
            client_id=client_id,
            agent_name=agent_name,
            status=status,
            latency_ms=round(latency_ms, 3),
            input_summary=input_summary,
            output_payload=output_payload,
        )
        db.add(ev)
        db.flush()

    def run_for_client(
        self,
        db: Session,
        *,
        client_id: int,
        objective: str = "risk_constrained",
        dry_run: bool = False,
        auto_execute: bool = True,
        trigger_type: str = "MANUAL",
        simulate_failure_node: str | None = None,
    ) -> dict[str, Any]:
        run_id = f"RUN-{uuid.uuid4().hex[:12].upper()}"
        run_row = AgentRun(
            run_id=run_id,
            client_id=client_id,
            trigger_type=trigger_type,
            status="RUNNING",
            current_node="market_intelligence",
        )
        db.add(run_row)
        db.commit()

        scoped = _load_client_scoped_inputs(db, client_id)

        def node_market(state: OrchestratorState) -> OrchestratorState:
            t0 = time.perf_counter()
            run_row.current_node = "market_intelligence"
            if state.get("simulate_failure_node") == "market_intelligence":
                raise TimeoutError("Simulated timeout in MarketIntelligenceAgent")
            out = self.market_agent.analyze(scoped["price_history"])
            lat = (time.perf_counter() - t0) * 1000.0
            summary = {
                "market_regime": out.market_regime,
                "ml_predicted_regime": out.ml_predicted_regime,
                "ml_confidence": out.ml_confidence,
                "risk_signals": out.risk_signals,
                "confidence": out.confidence,
            }
            self._record_event(
                db,
                run_id=run_id,
                client_id=client_id,
                agent_name=self.market_agent.name,
                status="SUCCESS",
                latency_ms=lat,
                input_summary={"assets": sorted(scoped["price_history"].keys())},
                output_payload=summary,
            )
            self.audit.append_event(
                db,
                event_type="MARKET_SIGNAL",
                actor=self.market_agent.name,
                decision=out.market_regime,
                client_id=client_id,
                evidence=summary,
            )
            return {**state, "market_regime": out.market_regime, "market_summary": summary}

        def node_optimize(state: OrchestratorState) -> OrchestratorState:
            t0 = time.perf_counter()
            run_row.current_node = "portfolio_optimization"
            if state.get("simulate_failure_node") == "portfolio_optimization":
                raise RuntimeError("Simulated solver failure in PortfolioOptimizationAgent")
            # Adjust risk aversion dynamically in crash/high-vol regimes
            ra = scoped["risk_aversion"]
            if state.get("market_regime") in ("CRASH", "HIGH_VOLATILITY"):
                ra *= 1.5
            res, proposal, drift = self.opt_agent.propose(
                db,
                client_id=client_id,
                portfolio_cash=scoped["portfolio"].cash_balance,
                holdings_qty=scoped["holdings_qty"],
                constraints_cfg=scoped["constraints_cfg"],
                price_history=scoped["price_history"],
                current_prices=scoped["current_prices"],
                liquidity_scores=scoped["liquidity_scores"],
                objective=objective,
                risk_aversion=ra,
                run_id=run_id,
            )
            lat = (time.perf_counter() - t0) * 1000.0
            self._record_event(
                db,
                run_id=run_id,
                client_id=client_id,
                agent_name=self.opt_agent.name,
                status="SUCCESS" if res.success else "FAILED",
                latency_ms=lat,
                input_summary={"objective": objective, "max_drift": drift["max_abs_drift"]},
                output_payload={
                    "proposal_id": proposal.proposal_id if proposal else None,
                    "solver_status": res.solver_status,
                    "trade_count": len(res.proposed_trades),
                },
            )
            self.audit.append_event(
                db,
                event_type="OPTIMIZATION_PROPOSAL",
                actor=self.opt_agent.name,
                decision=res.solver_status,
                client_id=client_id,
                proposal_id=proposal.proposal_id if proposal else None,
                evidence={"objective": objective, "expected_vol": res.expected_volatility},
            )
            return {
                **state,
                "proposal_id": proposal.proposal_id if proposal else None,
                "optimization_success": res.success,
            }

        def node_risk(state: OrchestratorState) -> OrchestratorState:
            t0 = time.perf_counter()
            run_row.current_node = "risk_assessment"
            if state.get("simulate_failure_node") == "risk_assessment":
                raise RuntimeError("Simulated failure in RiskAssessmentAgent")
            prop = (
                db.query(OptimizationProposal)
                .filter(OptimizationProposal.proposal_id == state["proposal_id"])
                .first()
            )
            weights = prop.proposed_weights if prop and prop.proposed_weights else {}
            metrics, risk_row = self.risk_agent.assess(
                db,
                client_id=client_id,
                weights=weights,
                cash_weight=0.01,
                price_history=scoped["price_history"],
                liquidity_scores=scoped["liquidity_scores"],
                max_permitted_drawdown=scoped["constraints_cfg"]["max_permitted_drawdown"],
                min_liquidity_ratio=scoped["constraints_cfg"]["min_liquidity_ratio"],
                proposal_id=state.get("proposal_id"),
            )
            lat = (time.perf_counter() - t0) * 1000.0
            self._record_event(
                db,
                run_id=run_id,
                client_id=client_id,
                agent_name=self.risk_agent.name,
                status="SUCCESS",
                latency_ms=lat,
                input_summary={"proposal_id": state.get("proposal_id")},
                output_payload={
                    "assessment_id": risk_row.assessment_id,
                    "alert_level": metrics["alert_level"],
                    "var_95": metrics["var_95"],
                },
            )
            self.audit.append_event(
                db,
                event_type="RISK_ASSESSMENT",
                actor=self.risk_agent.name,
                decision=metrics["alert_level"],
                client_id=client_id,
                proposal_id=state.get("proposal_id"),
                evidence={"volatility": metrics["volatility"], "var_95": metrics["var_95"]},
            )
            return {
                **state,
                "risk_alert_level": metrics["alert_level"],
                "assessment_id": risk_row.assessment_id,
            }

        def node_compliance(state: OrchestratorState) -> OrchestratorState:
            t0 = time.perf_counter()
            run_row.current_node = "compliance_verification"
            prop = (
                db.query(OptimizationProposal)
                .filter(OptimizationProposal.proposal_id == state["proposal_id"])
                .first()
            )
            result, decision_obj = self.compliance_agent.verify(db, prop)
            lat = (time.perf_counter() - t0) * 1000.0
            self._record_event(
                db,
                run_id=run_id,
                client_id=client_id,
                agent_name=self.compliance_agent.name,
                status="SUCCESS",
                latency_ms=lat,
                input_summary={"proposal_id": prop.proposal_id},
                output_payload={
                    "outcome": result.outcome,
                    "policy_version": result.policy_version,
                    "violations": result.violations,
                },
            )
            self.audit.append_event(
                db,
                event_type="COMPLIANCE_DECISION",
                actor=self.compliance_agent.name,
                decision=result.outcome,
                policy_version=result.policy_version,
                client_id=client_id,
                proposal_id=prop.proposal_id,
                evidence={"checks_passed": result.checks_passed, "violations": result.violations},
            )
            return {
                **state,
                "compliance_outcome": result.outcome,
                "compliance_decision_id": decision_obj.decision_id if decision_obj else None,
            }

        def node_execute(state: OrchestratorState) -> OrchestratorState:
            t0 = time.perf_counter()
            run_row.current_node = "execution"
            if state.get("dry_run") or not state.get("auto_execute"):
                self._record_event(
                    db,
                    run_id=run_id,
                    client_id=client_id,
                    agent_name=self.exec_agent.name,
                    status="SKIPPED",
                    latency_ms=0.0,
                    input_summary={"dry_run": state.get("dry_run")},
                    output_payload={"reason": "Dry-run or auto_execute=False"},
                )
                return {**state, "execution_status": "DRY_RUN_SKIPPED", "transaction_ids": [], "final_status": "COMPLETED"}

            prop = (
                db.query(OptimizationProposal)
                .filter(OptimizationProposal.proposal_id == state["proposal_id"])
                .first()
            )
            try:
                outcome = self.exec_agent.execute(db, prop)
                lat = (time.perf_counter() - t0) * 1000.0
                tx_ids = [t.transaction_id for t in outcome.transactions]
                self._record_event(
                    db,
                    run_id=run_id,
                    client_id=client_id,
                    agent_name=self.exec_agent.name,
                    status="SUCCESS",
                    latency_ms=lat,
                    input_summary={"proposal_id": prop.proposal_id},
                    output_payload={"transaction_ids": tx_ids, "idempotent_replay": outcome.idempotent_replay},
                )
                return {**state, "execution_status": "EXECUTED", "transaction_ids": tx_ids, "final_status": "COMPLETED"}
            except ExecutionError as exc:
                lat = (time.perf_counter() - t0) * 1000.0
                self._record_event(
                    db,
                    run_id=run_id,
                    client_id=client_id,
                    agent_name=self.exec_agent.name,
                    status="FAILED",
                    latency_ms=lat,
                    input_summary={"proposal_id": prop.proposal_id},
                    output_payload={"error": exc.message, "code": exc.code},
                )
                return {**state, "execution_status": exc.code, "transaction_ids": [], "final_status": "REJECTED", "error": exc.message}

        def node_human_wait(state: OrchestratorState) -> OrchestratorState:
            run_row.current_node = "human_review_wait"
            return {**state, "execution_status": "AWAITING_REVIEW", "transaction_ids": [], "final_status": "AWAITING_REVIEW"}

        def node_reject(state: OrchestratorState) -> OrchestratorState:
            run_row.current_node = "rejection_handler"
            return {**state, "execution_status": "REJECTED", "transaction_ids": [], "final_status": "REJECTED"}

        def route_after_optimize(state: OrchestratorState) -> str:
            return "risk_assessment" if state.get("optimization_success") else "rejection_handler"

        def route_after_compliance(state: OrchestratorState) -> str:
            out = state.get("compliance_outcome", "REJECT")
            if out == "ALLOW":
                return "execution"
            if out == "ESCALATE":
                return "human_review_wait"
            return "rejection_handler"

        graph = StateGraph(OrchestratorState)
        graph.add_node("market_intelligence", node_market)
        graph.add_node("portfolio_optimization", node_optimize)
        graph.add_node("risk_assessment", node_risk)
        graph.add_node("compliance_verification", node_compliance)
        graph.add_node("execution", node_execute)
        graph.add_node("human_review_wait", node_human_wait)
        graph.add_node("rejection_handler", node_reject)

        graph.set_entry_point("market_intelligence")
        graph.add_edge("market_intelligence", "portfolio_optimization")
        graph.add_conditional_edges("portfolio_optimization", route_after_optimize)
        graph.add_edge("risk_assessment", "compliance_verification")
        graph.add_conditional_edges("compliance_verification", route_after_compliance)
        graph.add_edge("execution", END)
        graph.add_edge("human_review_wait", END)
        graph.add_edge("rejection_handler", END)

        compiled = graph.compile()
        initial_state: OrchestratorState = {
            "run_id": run_id,
            "client_id": client_id,
            "objective": objective,
            "dry_run": dry_run,
            "auto_execute": auto_execute,
            "simulate_failure_node": simulate_failure_node,
            "timeout_seconds": self.timeout_seconds,
        }

        try:
            final_state = compiled.invoke(initial_state)
            run_row.status = final_state.get("final_status", "COMPLETED")
            run_row.state_snapshot = dict(final_state)
            run_row.completed_at = datetime.now(timezone.utc)
            db.commit()
            return dict(final_state)
        except Exception as exc:
            db.rollback()
            # Record controlled agent failure without executing any trade
            run_row_err = db.query(AgentRun).filter(AgentRun.run_id == run_id).first()
            if run_row_err:
                run_row_err.status = "FAILED"
                run_row_err.error_message = str(exc)
                run_row_err.completed_at = datetime.now(timezone.utc)
            self._record_event(
                db,
                run_id=run_id,
                client_id=client_id,
                agent_name="ORCHESTRATOR",
                status="FAILED",
                latency_ms=0.0,
                input_summary={"node": run_row.current_node},
                output_payload={"error": str(exc)},
            )
            self.audit.append_event(
                db,
                event_type="AGENT_FAILURE",
                actor="ORCHESTRATOR",
                decision="FAILED_SAFE_HALT",
                client_id=client_id,
                evidence={"run_id": run_id, "node": run_row.current_node, "error": str(exc)},
            )
            db.commit()
            return {
                "run_id": run_id,
                "client_id": client_id,
                "final_status": "FAILED",
                "execution_status": "HALTED_NO_EXECUTION",
                "transaction_ids": [],
                "error": str(exc),
            }

    def run_batch(
        self,
        client_ids: list[int],
        *,
        objective: str = "risk_constrained",
        dry_run: bool = False,
        auto_execute: bool = True,
        max_workers: int = 8,
    ) -> list[dict[str, Any]]:
        """Process multiple isolated client portfolios concurrently using separate DB sessions."""
        results: list[dict[str, Any]] = []

        def _worker(cid: int) -> dict[str, Any]:
            local_db = SessionLocal()
            try:
                return self.run_for_client(
                    local_db,
                    client_id=cid,
                    objective=objective,
                    dry_run=dry_run,
                    auto_execute=auto_execute,
                    trigger_type="BATCH",
                )
            finally:
                local_db.close()

        with ThreadPoolExecutor(max_workers=min(max_workers, max(1, len(client_ids)))) as pool:
            futs = {pool.submit(_worker, cid): cid for cid in client_ids}
            for fut in as_completed(futs):
                results.append(fut.result())

        results.sort(key=lambda r: r.get("client_id", 0))
        return results
