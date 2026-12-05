"""Pre-Trade Authorization Gateway integrating PolicyEngine, DB state, and Audit."""

from decimal import Decimal
import uuid

from sqlalchemy.orm import Session

from app.compliance.policy_engine import DeterministicPolicyEngine, PolicyEvaluationResult
from app.database.models import (
    Asset,
    Client,
    ComplianceDecision,
    CompliancePolicy,
    MarketPrice,
    OptimizationProposal,
    Portfolio,
    RiskAssessment,
    Transaction,
)


class PreTradeAuthorizationGateway:
    """Separately invoked pre-trade compliance gate."""

    def __init__(self):
        self.engine = DeterministicPolicyEngine()

    def get_active_policy_version(self, db: Session) -> str:
        policy = (
            db.query(CompliancePolicy)
            .filter(CompliancePolicy.is_active.is_(True))
            .order_by(CompliancePolicy.id.desc())
            .first()
        )
        return policy.policy_version if policy else "v1.0.0"

    def _latest_prices_map(self, db: Session) -> tuple[dict[str, Decimal], dict[str, float]]:
        assets = db.query(Asset).all()
        prices: dict[str, Decimal] = {}
        liquidity: dict[str, float] = {}
        for a in assets:
            liquidity[a.symbol] = float(a.liquidity_score)
            latest = (
                db.query(MarketPrice)
                .filter(MarketPrice.asset_id == a.id)
                .order_by(MarketPrice.sim_day.desc(), MarketPrice.id.desc())
                .first()
            )
            prices[a.symbol] = latest.close_price if latest else a.initial_price
        return prices, liquidity

    def verify_proposal(
        self,
        db: Session,
        proposal: OptimizationProposal,
        persist: bool = True,
    ) -> tuple[PolicyEvaluationResult, ComplianceDecision | None]:
        client = db.query(Client).filter(Client.id == proposal.client_id).first()
        if not client or not client.constraints or not client.portfolio:
            res = PolicyEvaluationResult(
                outcome="REJECT",
                policy_version=self.get_active_policy_version(db),
                violations=[{"check": "1_CLIENT_IDENTITY", "severity": "HARD", "detail": "Client or portfolio missing"}],
                explanation="Client, constraints, or portfolio record not found.",
            )
            return res, None

        portfolio: Portfolio = client.portfolio
        constraints = client.constraints
        policy_version = self.get_active_policy_version(db)
        prices_map, liquidity_map = self._latest_prices_map(db)

        holdings_qty = {
            h.asset.symbol: h.quantity for h in portfolio.holdings if h.asset is not None
        }
        already_exec = (
            db.query(Transaction)
            .filter(Transaction.proposal_id == proposal.proposal_id, Transaction.status == "EXECUTED")
            .first()
            is not None
        )
        latest_risk = (
            db.query(RiskAssessment)
            .filter(RiskAssessment.client_id == client.id)
            .order_by(RiskAssessment.id.desc())
            .first()
        )
        risk_alert = latest_risk.alert_level if latest_risk else "LOW"

        constraints_cfg = {
            "max_single_asset_exposure": float(constraints.max_single_asset_exposure),
            "min_liquidity_ratio": float(constraints.min_liquidity_ratio),
            "max_permitted_drawdown": float(constraints.max_permitted_drawdown),
            "restricted_assets": constraints.restricted_assets or [],
            "permitted_assets": constraints.permitted_assets or [],
            "tx_cost_bps": float(constraints.tx_cost_bps),
            "max_transaction_value": float(constraints.max_transaction_value),
        }

        result = self.engine.evaluate(
            client_active=client.is_active,
            client_id=client.id,
            proposal_id=proposal.proposal_id,
            proposal_client_id=proposal.client_id,
            solver_status=proposal.solver_status,
            expires_at=proposal.expires_at,
            idempotency_key=proposal.idempotency_key,
            already_executed=already_exec,
            cash_balance=portfolio.cash_balance,
            holdings_qty=holdings_qty,
            current_prices=prices_map,
            proposed_weights=proposal.proposed_weights or {},
            proposed_trades=proposal.proposed_trades or [],
            constraints_cfg=constraints_cfg,
            liquidity_scores=liquidity_map,
            policy_version=policy_version,
            risk_alert_level=risk_alert,
        )

        decision_obj: ComplianceDecision | None = None
        if persist:
            decision_obj = ComplianceDecision(
                decision_id=f"DEC-{uuid.uuid4().hex[:12].upper()}",
                proposal_id=proposal.proposal_id,
                client_id=client.id,
                policy_version=policy_version,
                outcome=result.outcome,
                checks_passed=result.checks_passed,
                violations=result.violations,
                explanation=result.explanation,
            )
            db.add(decision_obj)
            if result.outcome == "ALLOW":
                proposal.status = "VERIFIED_ALLOW"
            elif result.outcome == "REJECT":
                proposal.status = "REJECTED"
            elif result.outcome == "ESCALATE":
                proposal.status = "ESCALATED"
            elif result.outcome == "PENDING":
                proposal.status = "PENDING_VERIFICATION"
            db.flush()

        return result, decision_obj
