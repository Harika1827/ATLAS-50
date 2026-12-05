"""Pydantic v2 request/response schemas for ATLAS-50."""

from datetime import datetime
from decimal import Decimal
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator


class ORMBase(BaseModel):
    model_config = ConfigDict(from_attributes=True)


# --- Auth ---
class LoginRequest(BaseModel):
    username: str = Field(min_length=1, max_length=64)
    password: str = Field(min_length=1, max_length=128)


class UserSummary(ORMBase):
    id: int
    username: str
    email: str
    full_name: str
    role: str
    is_active: bool


class TokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    user: UserSummary


# --- Pagination ---
class PaginatedResponse(BaseModel):
    items: list[Any]
    total: int
    limit: int
    offset: int


# --- Clients & Constraints ---
RiskCategory = Literal["CONSERVATIVE", "MODERATE", "AGGRESSIVE"]


class ClientConstraintSchema(ORMBase):
    max_single_asset_exposure: Decimal = Field(gt=Decimal("0"), le=Decimal("1"))
    min_liquidity_ratio: Decimal = Field(ge=Decimal("0"), le=Decimal("1"))
    max_permitted_drawdown: Decimal = Field(gt=Decimal("0"), le=Decimal("1"))
    restricted_assets: list[str] = Field(default_factory=list)
    permitted_assets: list[str] = Field(default_factory=list)
    transaction_cost_preference: str = "LOW_COST"
    tx_cost_bps: Decimal = Field(ge=Decimal("0"), le=Decimal("500"))
    rebalancing_threshold: Decimal = Field(gt=Decimal("0"), le=Decimal("0.5"))
    max_transaction_value: Decimal = Field(gt=Decimal("0"))
    target_weights: dict[str, float] = Field(default_factory=dict)

    @field_validator("permitted_assets")
    @classmethod
    def check_overlap(cls, permitted: list[str], info):
        restricted = set(info.data.get("restricted_assets", []))
        overlap = restricted.intersection(set(permitted))
        if overlap:
            raise ValueError(f"Assets cannot be both permitted and restricted: {sorted(overlap)}")
        return permitted


class ClientCreateRequest(BaseModel):
    client_code: str = Field(min_length=3, max_length=32)
    name: str = Field(min_length=2, max_length=128)
    risk_category: RiskCategory
    investment_objective: str = Field(min_length=3, max_length=128)
    investment_horizon_months: int = Field(default=24, ge=1, le=360)
    initial_capital: Decimal = Field(gt=Decimal("0"))
    constraints: ClientConstraintSchema


class ClientUpdateRequest(BaseModel):
    name: str | None = Field(default=None, min_length=2, max_length=128)
    risk_category: RiskCategory | None = None
    investment_objective: str | None = None
    investment_horizon_months: int | None = Field(default=None, ge=1, le=360)
    constraints: ClientConstraintSchema | None = None


class HoldingResponse(ORMBase):
    asset_id: int
    symbol: str
    name: str
    category: str
    quantity: Decimal
    average_cost: Decimal
    market_value: Decimal
    weight: Decimal
    liquidity_score: Decimal


class PortfolioSummaryResponse(ORMBase):
    id: int
    client_id: int
    client_code: str | None = None
    client_name: str | None = None
    risk_category: str | None = None
    initial_capital: Decimal
    cash_balance: Decimal
    total_value: Decimal
    unrealized_pnl: Decimal
    return_pct: float = 0.0
    last_rebalanced_day: int
    version: int
    reconciled: bool = True
    updated_at: datetime


class PortfolioDetailResponse(PortfolioSummaryResponse):
    holdings: list[HoldingResponse] = Field(default_factory=list)
    constraints: ClientConstraintSchema | None = None


class ClientResponse(ORMBase):
    id: int
    client_code: str
    name: str
    risk_category: str
    investment_objective: str
    investment_horizon_months: int
    is_active: bool
    created_at: datetime
    constraints: ClientConstraintSchema | None = None
    portfolio_value: Decimal | None = None
    cash_balance: Decimal | None = None
    return_pct: float | None = None


# --- Market ---
MarketScenario = Literal[
    "bull",
    "bear",
    "sideways",
    "high_volatility",
    "crash",
    "recovery",
    "liquidity_stress",
]


class AssetResponse(ORMBase):
    id: int
    symbol: str
    name: str
    category: str
    initial_price: Decimal
    annual_drift: Decimal
    annual_volatility: Decimal
    liquidity_score: Decimal
    is_cash_equivalent: bool
    description: str


class SimulationScenarioRequest(BaseModel):
    scenario: MarketScenario
    seed: int = Field(default=42, ge=0, le=10_000_000)
    horizon_days: int = Field(default=504, ge=30, le=1008)


class SimulationControlRequest(BaseModel):
    steps: int = Field(default=1, ge=1, le=100)


# --- Optimization & Rebalance ---
OptimizationObjective = Literal[
    "min_variance",
    "max_sharpe",
    "risk_constrained",
    "target_rebalance",
]


class OptimizeRequest(BaseModel):
    objective: OptimizationObjective = "risk_constrained"
    risk_aversion: float = Field(default=2.5, gt=0.0, le=50.0)


class RebalanceRequest(BaseModel):
    objective: OptimizationObjective = "target_rebalance"
    dry_run: bool = False
    force: bool = False
    auto_execute: bool = True


class ProposedTradeSchema(BaseModel):
    symbol: str
    asset_id: int
    side: Literal["BUY", "SELL"]
    quantity: Decimal = Field(gt=Decimal("0"))
    estimated_price: Decimal = Field(gt=Decimal("0"))
    gross_amount: Decimal = Field(gt=Decimal("0"))
    estimated_cost: Decimal = Field(ge=Decimal("0"))


class ProposalResponse(ORMBase):
    proposal_id: str
    client_id: int
    run_id: str | None = None
    objective: str
    solver_status: str
    current_weights: dict[str, float]
    proposed_weights: dict[str, float]
    proposed_trades: list[dict[str, Any]]
    expected_return: Decimal
    expected_volatility: Decimal
    estimated_tx_cost: Decimal
    explanation: str
    status: str
    idempotency_key: str
    expires_at: datetime
    created_at: datetime


# --- Risk ---
class RiskAnalyzeRequest(BaseModel):
    client_id: int
    proposal_id: str | None = None
    scenario: MarketScenario | None = None


class RiskAssessmentResponse(ORMBase):
    assessment_id: str
    client_id: int
    proposal_id: str | None = None
    volatility: Decimal
    sharpe_ratio: Decimal
    max_drawdown: Decimal
    var_95: Decimal
    cvar_95: Decimal
    hhi_concentration: Decimal
    liquidity_ratio: Decimal
    correlation_risk: Decimal
    alert_level: str
    details: dict[str, Any]
    created_at: datetime


# --- Compliance ---
class ComplianceVerifyRequest(BaseModel):
    proposal_id: str


class ComplianceDecisionResponse(ORMBase):
    decision_id: str
    proposal_id: str
    client_id: int
    policy_version: str
    outcome: str
    checks_passed: list[str]
    violations: list[dict[str, Any]]
    explanation: str
    decided_at: datetime


# --- Execution ---
class ExecuteTransactionRequest(BaseModel):
    proposal_id: str
    idempotency_key: str | None = None


class TransactionResponse(ORMBase):
    transaction_id: str
    client_id: int
    proposal_id: str
    authorization_id: str
    asset_id: int
    asset_symbol: str | None = None
    side: str
    quantity: Decimal
    execution_price: Decimal
    gross_amount: Decimal
    transaction_cost: Decimal
    net_amount: Decimal
    idempotency_key: str
    status: str
    executed_at: datetime


# --- Human Review ---
class ReviewDecisionRequest(BaseModel):
    comment: str = Field(min_length=3, max_length=1000)
    execute_immediately: bool = True


class HumanReviewResponse(ORMBase):
    review_id: str
    proposal_id: str
    client_id: int
    reviewer_id: int
    action: str
    comment: str
    reviewed_at: datetime


# --- Agents ---
class AgentRunRequest(BaseModel):
    client_id: int | None = None
    client_ids: list[int] | None = None
    objective: OptimizationObjective = "risk_constrained"
    dry_run: bool = False
    auto_execute: bool = True
    simulate_failure_node: str | None = None


# --- Audit ---
class AuditLogResponse(ORMBase):
    id: int
    record_id: str
    sequence_number: int
    previous_hash: str
    current_hash: str
    event_type: str
    client_id: int | None
    proposal_id: str | None
    actor: str
    decision: str
    policy_version: str
    evidence_json: dict[str, Any]
    created_at: datetime


class AuditVerifyResponse(BaseModel):
    valid: bool
    checked_records: int
    broken_at_sequence: int | None = None
    broken_record_id: str | None = None
    reason: str | None = None
