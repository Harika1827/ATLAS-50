"""Agent 3: Risk Assessment Agent."""

from decimal import Decimal
from typing import Any
import uuid

from sqlalchemy.orm import Session

from app.database.models import RiskAssessment
from app.risk.risk_engine import evaluate_portfolio_risk


class RiskAssessmentAgent:
    """Agent 3: Computes empirical portfolio risk metrics (never invented numbers)."""

    name = "RISK_ASSESSMENT_AGENT"

    def assess(
        self,
        db: Session,
        *,
        client_id: int,
        weights: dict[str, float],
        cash_weight: float,
        price_history: dict[str, list[float]],
        liquidity_scores: dict[str, float],
        max_permitted_drawdown: float,
        min_liquidity_ratio: float,
        proposal_id: str | None = None,
    ) -> tuple[dict[str, Any], RiskAssessment]:
        metrics = evaluate_portfolio_risk(
            weights=weights,
            cash_weight=cash_weight,
            price_history=price_history,
            liquidity_scores=liquidity_scores,
            max_permitted_drawdown=max_permitted_drawdown,
            min_liquidity_ratio=min_liquidity_ratio,
        )

        record = RiskAssessment(
            assessment_id=f"RISK-{uuid.uuid4().hex[:12].upper()}",
            client_id=client_id,
            proposal_id=proposal_id,
            volatility=Decimal(str(metrics["volatility"])),
            sharpe_ratio=Decimal(str(metrics["sharpe_ratio"])),
            max_drawdown=Decimal(str(metrics["max_drawdown"])),
            var_95=Decimal(str(metrics["var_95"])),
            cvar_95=Decimal(str(metrics["cvar_95"])),
            hhi_concentration=Decimal(str(metrics["hhi_concentration"])),
            liquidity_ratio=Decimal(str(metrics["liquidity_ratio"])),
            correlation_risk=Decimal(str(metrics["correlation_risk"])),
            alert_level=metrics["alert_level"],
            details={
                "parametric_var_95": metrics["parametric_var_95"],
                "alerts": metrics["alerts"],
                "methodology": metrics["methodology"],
            },
        )
        db.add(record)
        db.flush()
        return metrics, record
