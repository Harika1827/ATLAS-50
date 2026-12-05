# ATLAS-50 Phased Development Roadmap

## Phase 0: Architecture & Contracts (Completed First)
- Analyze requirements, define 18-table DB schema, REST API contracts, 15 system invariants, threat model, and roadmap.
- Outputs: `docs/architecture.md`, `docs/database_design.md`, `docs/api_contract.md`, `docs/system_invariants.md`, `docs/development_roadmap.md`.

## Phase 1: Backend Foundation & Database Layer
- Configuration (`core/config.py`), structured logging (`core/logging.py`), JWT/RBAC security (`core/security.py`).
- SQLAlchemy 2.0 ORM models (`database/models.py`), Pydantic v2 schemas (`database/schemas.py`), session/locking utilities (`database/session.py`), Alembic setup.
- Deterministic synthetic seeding for 50 clients, 6 assets, default users/roles, and active compliance policy (`v1.0.0`).

## Phase 2: Quantitative Core (Market, Optimization, Risk)
- Correlated multi-regime market simulator (`market/simulator.py`, `scenarios.py`, `indicators.py`) for 504 trading days across 7 market regimes.
- CVXPY convex portfolio optimizer (`portfolio/optimizer.py`) supporting 4 objectives + transaction cost penalty + baseline comparison.
- Rebalancing engine (`portfolio/rebalancer.py`) with drift thresholds, cooldowns, minimum trade size, and dry-run mode.
- Financial risk engine (`risk/risk_engine.py`, `var.py`, `cvar.py`) with numerical unit tests.

## Phase 3: Control Plane (Compliance Gateway, Execution, Audit)
- 12-check deterministic `PreTradeAuthorizationGateway` and `PolicyEngine`.
- Atomic `ExecutionEngine` with `Decimal` precision, OCC locking, idempotency keys, and `reconcile_portfolio()`.
- Tamper-evident SHA-256 `AuditManager` + `verify_chain()` + `MonitoringRecoveryAgent` services.

## Phase 4: Multi-Agent System & LangGraph Orchestrator
- 6 specialized agents (`MarketIntelligenceAgent`, `PortfolioOptimizationAgent`, `RiskAssessmentAgent`, `ComplianceAgent`, `ExecutionAgent`, `MonitoringRecoveryAgent`).
- `LangGraph` explicit state machine (`orchestrator.py`) with client-scoped contexts, timeouts, retries, human-review checkpoints, and recovery.

## Phase 5: FastAPI REST Layer
- Full implementation of Client, Market, Agent, Portfolio, Risk, Compliance, Transaction, Review, Audit, Analytics, and System APIs.
- RBAC enforcement, pagination, error handling, OpenAPI docs.

## Phase 6: Institutional React Dashboard
- React + TypeScript + Vite + Tailwind + Recharts UI with dark-navy / cyan institutional theme.
- All 11 required pages connected to real backend endpoints + interactive auth/login + scenario controls + review workflow.

## Phase 7: Verification, Adversarial Testing & Benchmarking
- Unit, integration, invariant (15 invariants), adversarial (16 scenarios), and concurrency test suites via `pytest`.
- `load_tests/locustfile.py` benchmark execution and honest report (`docs/benchmark_report.md`).
- `docs/testing_strategy.md`, `docs/known_limitations.md`, `Dockerfile`, `docker-compose.yml`, `Makefile`, `README.md`, `SUBMISSION.md`.
