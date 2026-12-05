"""SQLAlchemy 2.0 ORM models for all 18 ATLAS-50 tables.

Monetary balances, asset prices, quantities, and weights use SQL NUMERIC
mapped to Python Decimal to prevent binary floating-point drift.
"""

from datetime import datetime, timezone
from decimal import Decimal
from typing import Any

from sqlalchemy import (
    JSON,
    Boolean,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database.session import Base


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


MONEY = Numeric(18, 6, asdecimal=True)
QTY = Numeric(18, 6, asdecimal=True)
RATIO = Numeric(10, 6, asdecimal=True)


# 1. roles
class Role(Base):
    __tablename__ = "roles"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    name: Mapped[str] = mapped_column(String(32), unique=True, nullable=False)
    description: Mapped[str] = mapped_column(String(255), nullable=False, default="")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)

    users: Mapped[list["User"]] = relationship(back_populates="role")


# 2. users
class User(Base):
    __tablename__ = "users"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    username: Mapped[str] = mapped_column(String(64), unique=True, nullable=False, index=True)
    email: Mapped[str] = mapped_column(String(128), unique=True, nullable=False)
    full_name: Mapped[str] = mapped_column(String(128), nullable=False)
    hashed_password: Mapped[str] = mapped_column(String(255), nullable=False)
    role_id: Mapped[int] = mapped_column(ForeignKey("roles.id", ondelete="RESTRICT"), nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)

    role: Mapped["Role"] = relationship(back_populates="users")


# 3. clients
class Client(Base):
    __tablename__ = "clients"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    client_code: Mapped[str] = mapped_column(String(32), unique=True, nullable=False, index=True)
    name: Mapped[str] = mapped_column(String(128), nullable=False)
    risk_category: Mapped[str] = mapped_column(String(24), nullable=False, index=True)  # CONSERVATIVE | MODERATE | AGGRESSIVE
    investment_objective: Mapped[str] = mapped_column(String(128), nullable=False)
    investment_horizon_months: Mapped[int] = mapped_column(Integer, nullable=False, default=24)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)

    constraints: Mapped["ClientConstraint"] = relationship(
        back_populates="client", uselist=False, cascade="all, delete-orphan"
    )
    portfolio: Mapped["Portfolio"] = relationship(
        back_populates="client", uselist=False, cascade="all, delete-orphan"
    )


# 4. client_constraints
class ClientConstraint(Base):
    __tablename__ = "client_constraints"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    client_id: Mapped[int] = mapped_column(
        ForeignKey("clients.id", ondelete="CASCADE"), unique=True, nullable=False
    )
    max_single_asset_exposure: Mapped[Decimal] = mapped_column(RATIO, nullable=False)
    min_liquidity_ratio: Mapped[Decimal] = mapped_column(RATIO, nullable=False)
    max_permitted_drawdown: Mapped[Decimal] = mapped_column(RATIO, nullable=False)
    restricted_assets: Mapped[list[str]] = mapped_column(JSON, nullable=False, default=list)
    permitted_assets: Mapped[list[str]] = mapped_column(JSON, nullable=False, default=list)
    transaction_cost_preference: Mapped[str] = mapped_column(String(32), nullable=False, default="LOW_COST")
    tx_cost_bps: Mapped[Decimal] = mapped_column(RATIO, nullable=False, default=Decimal("10.000000"))
    rebalancing_threshold: Mapped[Decimal] = mapped_column(RATIO, nullable=False, default=Decimal("0.050000"))
    max_transaction_value: Mapped[Decimal] = mapped_column(MONEY, nullable=False, default=Decimal("250000.000000"))
    target_weights: Mapped[dict[str, float]] = mapped_column(JSON, nullable=False, default=dict)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow, nullable=False)

    client: Mapped["Client"] = relationship(back_populates="constraints")


# 5. assets
class Asset(Base):
    __tablename__ = "assets"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    symbol: Mapped[str] = mapped_column(String(24), unique=True, nullable=False, index=True)
    name: Mapped[str] = mapped_column(String(128), nullable=False)
    category: Mapped[str] = mapped_column(String(64), nullable=False)
    initial_price: Mapped[Decimal] = mapped_column(MONEY, nullable=False)
    annual_drift: Mapped[Decimal] = mapped_column(RATIO, nullable=False)
    annual_volatility: Mapped[Decimal] = mapped_column(RATIO, nullable=False)
    liquidity_score: Mapped[Decimal] = mapped_column(RATIO, nullable=False)  # 0.0 to 1.0 (1.0 = cash-like)
    is_cash_equivalent: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False, default="")


# 6. market_prices
class MarketPrice(Base):
    __tablename__ = "market_prices"
    __table_args__ = (
        UniqueConstraint("asset_id", "scenario", "sim_day", name="uq_market_price_asset_scenario_day"),
        Index("ix_market_prices_scenario_day", "scenario", "sim_day"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    asset_id: Mapped[int] = mapped_column(ForeignKey("assets.id", ondelete="CASCADE"), nullable=False)
    scenario: Mapped[str] = mapped_column(String(32), nullable=False)
    sim_day: Mapped[int] = mapped_column(Integer, nullable=False)
    price_date: Mapped[str] = mapped_column(String(16), nullable=False)
    close_price: Mapped[Decimal] = mapped_column(MONEY, nullable=False)
    daily_return: Mapped[Decimal] = mapped_column(RATIO, nullable=False, default=Decimal("0"))
    log_return: Mapped[Decimal] = mapped_column(RATIO, nullable=False, default=Decimal("0"))
    rolling_volatility: Mapped[Decimal] = mapped_column(RATIO, nullable=False, default=Decimal("0"))
    regime_label: Mapped[str] = mapped_column(String(32), nullable=False, default="NORMAL")
    seed: Mapped[int] = mapped_column(Integer, nullable=False, default=42)

    asset: Mapped["Asset"] = relationship()


# 7. portfolios
class Portfolio(Base):
    __tablename__ = "portfolios"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    client_id: Mapped[int] = mapped_column(
        ForeignKey("clients.id", ondelete="CASCADE"), unique=True, nullable=False
    )
    initial_capital: Mapped[Decimal] = mapped_column(MONEY, nullable=False)
    cash_balance: Mapped[Decimal] = mapped_column(MONEY, nullable=False)
    total_value: Mapped[Decimal] = mapped_column(MONEY, nullable=False)
    unrealized_pnl: Mapped[Decimal] = mapped_column(MONEY, nullable=False, default=Decimal("0"))
    last_rebalanced_day: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    version: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow, nullable=False)

    client: Mapped["Client"] = relationship(back_populates="portfolio")
    holdings: Mapped[list["Holding"]] = relationship(back_populates="portfolio", cascade="all, delete-orphan")


# 8. holdings
class Holding(Base):
    __tablename__ = "holdings"
    __table_args__ = (
        UniqueConstraint("portfolio_id", "asset_id", name="uq_holding_portfolio_asset"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    portfolio_id: Mapped[int] = mapped_column(ForeignKey("portfolios.id", ondelete="CASCADE"), nullable=False)
    asset_id: Mapped[int] = mapped_column(ForeignKey("assets.id", ondelete="RESTRICT"), nullable=False)
    quantity: Mapped[Decimal] = mapped_column(QTY, nullable=False, default=Decimal("0"))
    average_cost: Mapped[Decimal] = mapped_column(MONEY, nullable=False, default=Decimal("0"))
    market_value: Mapped[Decimal] = mapped_column(MONEY, nullable=False, default=Decimal("0"))
    weight: Mapped[Decimal] = mapped_column(RATIO, nullable=False, default=Decimal("0"))
    version: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow, nullable=False)

    portfolio: Mapped["Portfolio"] = relationship(back_populates="holdings")
    asset: Mapped["Asset"] = relationship()


# 9. agent_runs
class AgentRun(Base):
    __tablename__ = "agent_runs"
    __table_args__ = (Index("ix_agent_runs_status", "status", "started_at"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    run_id: Mapped[str] = mapped_column(String(64), unique=True, nullable=False, index=True)
    client_id: Mapped[int] = mapped_column(ForeignKey("clients.id", ondelete="CASCADE"), nullable=False, index=True)
    trigger_type: Mapped[str] = mapped_column(String(32), nullable=False, default="MANUAL")
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="PENDING")  # PENDING|RUNNING|AWAITING_REVIEW|COMPLETED|REJECTED|FAILED
    current_node: Mapped[str] = mapped_column(String(64), nullable=False, default="init")
    retry_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    state_snapshot: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


# 10. agent_events
class AgentEvent(Base):
    __tablename__ = "agent_events"
    __table_args__ = (Index("ix_agent_events_run", "run_id", "created_at"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    run_id: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    client_id: Mapped[int] = mapped_column(ForeignKey("clients.id", ondelete="CASCADE"), nullable=False, index=True)
    agent_name: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    status: Mapped[str] = mapped_column(String(24), nullable=False)  # SUCCESS | FAILED | SKIPPED | TIMEOUT
    latency_ms: Mapped[Decimal] = mapped_column(Numeric(12, 3, asdecimal=True), nullable=False, default=Decimal("0"))
    input_summary: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)
    output_payload: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)


# 11. optimization_proposals
class OptimizationProposal(Base):
    __tablename__ = "optimization_proposals"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    proposal_id: Mapped[str] = mapped_column(String(64), unique=True, nullable=False, index=True)
    client_id: Mapped[int] = mapped_column(ForeignKey("clients.id", ondelete="CASCADE"), nullable=False, index=True)
    run_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    objective: Mapped[str] = mapped_column(String(48), nullable=False)
    solver_status: Mapped[str] = mapped_column(String(32), nullable=False)
    current_weights: Mapped[dict[str, float]] = mapped_column(JSON, nullable=False, default=dict)
    proposed_weights: Mapped[dict[str, float]] = mapped_column(JSON, nullable=False, default=dict)
    proposed_trades: Mapped[list[dict[str, Any]]] = mapped_column(JSON, nullable=False, default=list)
    expected_return: Mapped[Decimal] = mapped_column(RATIO, nullable=False, default=Decimal("0"))
    expected_volatility: Mapped[Decimal] = mapped_column(RATIO, nullable=False, default=Decimal("0"))
    estimated_tx_cost: Mapped[Decimal] = mapped_column(MONEY, nullable=False, default=Decimal("0"))
    explanation: Mapped[str] = mapped_column(Text, nullable=False, default="")
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="DRAFT", index=True)  # DRAFT|VERIFIED_ALLOW|ESCALATED|APPROVED|REJECTED|EXECUTED|FAILED
    idempotency_key: Mapped[str] = mapped_column(String(96), unique=True, nullable=False)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)


# 12. risk_assessments
class RiskAssessment(Base):
    __tablename__ = "risk_assessments"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    assessment_id: Mapped[str] = mapped_column(String(64), unique=True, nullable=False, index=True)
    client_id: Mapped[int] = mapped_column(ForeignKey("clients.id", ondelete="CASCADE"), nullable=False, index=True)
    proposal_id: Mapped[str | None] = mapped_column(String(64), nullable=True, index=True)
    volatility: Mapped[Decimal] = mapped_column(RATIO, nullable=False)
    sharpe_ratio: Mapped[Decimal] = mapped_column(RATIO, nullable=False)
    max_drawdown: Mapped[Decimal] = mapped_column(RATIO, nullable=False)
    var_95: Mapped[Decimal] = mapped_column(RATIO, nullable=False)
    cvar_95: Mapped[Decimal] = mapped_column(RATIO, nullable=False)
    hhi_concentration: Mapped[Decimal] = mapped_column(RATIO, nullable=False)
    liquidity_ratio: Mapped[Decimal] = mapped_column(RATIO, nullable=False)
    correlation_risk: Mapped[Decimal] = mapped_column(RATIO, nullable=False)
    alert_level: Mapped[str] = mapped_column(String(16), nullable=False, default="LOW")  # LOW|MEDIUM|HIGH|CRITICAL
    details: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)


# 13. compliance_policies
class CompliancePolicy(Base):
    __tablename__ = "compliance_policies"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    policy_version: Mapped[str] = mapped_column(String(32), unique=True, nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False, default="")
    rules_json: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)


# 14. compliance_decisions
class ComplianceDecision(Base):
    __tablename__ = "compliance_decisions"
    __table_args__ = (Index("ix_compliance_decisions_outcome", "outcome", "decided_at"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    decision_id: Mapped[str] = mapped_column(String(64), unique=True, nullable=False, index=True)
    proposal_id: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    client_id: Mapped[int] = mapped_column(ForeignKey("clients.id", ondelete="RESTRICT"), nullable=False, index=True)
    policy_version: Mapped[str] = mapped_column(
        ForeignKey("compliance_policies.policy_version", ondelete="RESTRICT"), nullable=False
    )
    outcome: Mapped[str] = mapped_column(String(16), nullable=False)  # ALLOW|REJECT|ESCALATE|PENDING
    checks_passed: Mapped[list[str]] = mapped_column(JSON, nullable=False, default=list)
    violations: Mapped[list[dict[str, Any]]] = mapped_column(JSON, nullable=False, default=list)
    explanation: Mapped[str] = mapped_column(Text, nullable=False, default="")
    decided_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)


# 15. transactions
class Transaction(Base):
    __tablename__ = "transactions"
    __table_args__ = (Index("ix_transactions_client_executed", "client_id", "executed_at"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    transaction_id: Mapped[str] = mapped_column(String(64), unique=True, nullable=False, index=True)
    client_id: Mapped[int] = mapped_column(ForeignKey("clients.id", ondelete="RESTRICT"), nullable=False)
    proposal_id: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    authorization_id: Mapped[str] = mapped_column(String(64), nullable=False)
    asset_id: Mapped[int] = mapped_column(ForeignKey("assets.id", ondelete="RESTRICT"), nullable=False)
    side: Mapped[str] = mapped_column(String(8), nullable=False)  # BUY | SELL
    quantity: Mapped[Decimal] = mapped_column(QTY, nullable=False)
    execution_price: Mapped[Decimal] = mapped_column(MONEY, nullable=False)
    gross_amount: Mapped[Decimal] = mapped_column(MONEY, nullable=False)
    transaction_cost: Mapped[Decimal] = mapped_column(MONEY, nullable=False)
    net_amount: Mapped[Decimal] = mapped_column(MONEY, nullable=False)
    idempotency_key: Mapped[str] = mapped_column(String(128), unique=True, nullable=False)
    status: Mapped[str] = mapped_column(String(24), nullable=False, default="EXECUTED")
    executed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)

    asset: Mapped["Asset"] = relationship()


# 16. human_reviews
class HumanReview(Base):
    __tablename__ = "human_reviews"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    review_id: Mapped[str] = mapped_column(String(64), unique=True, nullable=False, index=True)
    proposal_id: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    client_id: Mapped[int] = mapped_column(ForeignKey("clients.id", ondelete="RESTRICT"), nullable=False)
    reviewer_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"), nullable=False)
    action: Mapped[str] = mapped_column(String(16), nullable=False)  # APPROVE | REJECT
    comment: Mapped[str] = mapped_column(Text, nullable=False, default="")
    reviewed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)


# 17. audit_logs (Append-only SHA-256 hash-chained ledger)
class AuditLog(Base):
    __tablename__ = "audit_logs"
    __table_args__ = (Index("ix_audit_logs_client_seq", "client_id", "sequence_number"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    record_id: Mapped[str] = mapped_column(String(64), unique=True, nullable=False)
    sequence_number: Mapped[int] = mapped_column(Integer, unique=True, nullable=False)
    previous_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    current_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    event_type: Mapped[str] = mapped_column(String(48), nullable=False, index=True)
    client_id: Mapped[int | None] = mapped_column(Integer, nullable=True, index=True)
    proposal_id: Mapped[str | None] = mapped_column(String(64), nullable=True, index=True)
    actor: Mapped[str] = mapped_column(String(64), nullable=False)
    decision: Mapped[str] = mapped_column(String(64), nullable=False)
    policy_version: Mapped[str] = mapped_column(String(32), nullable=False, default="v1.0.0")
    evidence_json: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)


# 18. system_health_events
class SystemHealthEvent(Base):
    __tablename__ = "system_health_events"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    event_id: Mapped[str] = mapped_column(String(64), unique=True, nullable=False)
    component: Mapped[str] = mapped_column(String(48), nullable=False, index=True)
    status: Mapped[str] = mapped_column(String(24), nullable=False)  # HEALTHY | DEGRADED | DOWN
    latency_ms: Mapped[Decimal] = mapped_column(Numeric(12, 3, asdecimal=True), nullable=False, default=Decimal("0"))
    details_json: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)
