# ATLAS-50

**Autonomous Multi-Agent Portfolio Intelligence, Risk Optimization, and Zero-Breach Compliance Orchestration Platform**

> **Simulation Disclaimer**: All clients, assets, market prices, and trades in ATLAS-50 are 100% synthetic. No live brokerage connections or real financial transactions occur.

---

## 1. Project Overview

ATLAS-50 manages **50 independent synthetic client portfolios** (`CONSERVATIVE`, `MODERATE`, `AGGRESSIVE`) over a simulated **24-month (504-trading-day)** investment horizon. It combines quantitative portfolio optimization (`CVXPY`), empirical risk analytics (Historical VaR/CVaR, Max Drawdown, HHI), a LangGraph multi-agent workflow with an `XGBoost`/`scikit-learn` market regime classifier, a **deterministic 12-check Compliance Gateway** that AI agents cannot override, atomic `Decimal` trade execution with Optimistic Concurrency Control, and a tamper-evident **SHA-256 hash-chained audit ledger**, surfaced through an 11-page React + TypeScript institutional dashboard.

## 2. Problem Statement

Autonomous financial agents introduce acute safety risks if probabilistic AI models are permitted to control hard portfolio mandates, execute trades without atomic concurrency guards, or leak client constraints across accounts. ATLAS-50 solves this by cleanly separating **advisory multi-agent intelligence** from **deterministic pre-trade authorization and ACID execution**.

## 3. System Architecture

```
React Institutional Dashboard (11 Pages, TypeScript + Tailwind + Recharts)
                                |  REST / JWT + RBAC
FastAPI Backend (40+ endpoints, /health, /ready, /metrics)
   |-- Client Engine (50 isolated mandates, NUMERIC(18,6))
   |-- Market Simulator (6 correlated assets, 7 scenarios, 504 days)
   |-- Quantitative Engines (CVXPY Optimizer + Risk VaR/CVaR Engine)
   |-- Deterministic Compliance Gateway (12 checks: ALLOW/REJECT/ESCALATE/PENDING)
   |-- Execution Engine (Idempotency + OCC + Cash/Holdings Reconciliation)
   |-- Audit Ledger (Append-only SHA-256 hash chain)
   '-- LangGraph Multi-Agent Orchestrator (6 Scoped Agents)
```

Detailed architecture documents:
- [architecture.md](docs/architecture.md)
- [database_design.md](docs/database_design.md)
- [api_contract.md](docs/api_contract.md)
- [system_invariants.md](docs/system_invariants.md)
- [testing_strategy.md](docs/testing_strategy.md)
- [benchmark_report.md](docs/benchmark_report.md)
- [known_limitations.md](docs/known_limitations.md)

## 4. Multi-Agent Workflow (LangGraph)

1. **Market Intelligence Agent**: Analyzes 6-asset series, detects volatility spikes & 2.5-sigma price anomalies, and classifies regimes using quantitative indicators + an `XGBoost` (`scikit-learn` fallback) classifier. Read-only.
2. **Portfolio Optimization Agent**: Computes allocation drift and solves `CVXPY` mean-variance / risk-constrained optimization within single-client bounds. Failed optimizations yield `status="FAILED"` with zero executable trades.
3. **Risk Assessment Agent**: Computes annualized volatility, Sharpe ratio, Max Drawdown, Historical 95% VaR & CVaR, HHI concentration, correlation risk, and liquidity ratio.
4. **Compliance Agent**: Invokes the deterministic `PreTradeAuthorizationGateway`; explains outcomes without override authority.
5. **Execution Agent**: Revalidates authorization and executes approved proposals atomically with idempotency keys and OCC versioning.
6. **Monitoring & Recovery Agent**: Monitors DB/Redis/queue health and recovers stale/failed runs without duplicating executed trades.

## 5. Technology Stack

- **Backend**: Python 3.12, FastAPI, Pydantic v2, SQLAlchemy 2.0, Alembic, Uvicorn
- **Quant & ML**: NumPy, Pandas, SciPy, CVXPY, Scikit-learn, XGBoost, LangGraph
- **Frontend**: React 18, TypeScript, Vite, Tailwind CSS, Recharts, Axios, React Router, Lucide Icons
- **Infrastructure**: PostgreSQL 16, Redis 7, Docker & Docker Compose (with SQLite + in-memory fallback for zero-dependency local dev)
- **Testing**: Pytest, Hypothesis, Locust, Ruff

## 6. Database Design

18 normalized relational tables (`roles`, `users`, `clients`, `client_constraints`, `assets`, `market_prices`, `portfolios`, `holdings`, `agent_runs`, `agent_events`, `optimization_proposals`, `risk_assessments`, `compliance_policies`, `compliance_decisions`, `transactions`, `human_reviews`, `audit_logs`, `system_health_events`) using `NUMERIC(18, 6)` (`Decimal`) for monetary balances and `version` columns for OCC.

## 7. Installation & Execution

### Local Development (No External DB or Paid API Keys Required)
```bash
cp .env.example .env
make install
```

Run backend & frontend:
```bash
make run-backend   # http://127.0.0.1:8000 (Swagger UI at /docs)
make run-frontend  # http://127.0.0.1:5173
```

### Docker Compose (PostgreSQL + Redis + Backend + Frontend)
```bash
docker compose up --build
```

### Seeded Local RBAC Demo Accounts
| Username | Password | Role |
|---|---|---|
| `admin` | `AtlasAdmin!2026` | Full control, client CRUD, simulation, execution, review |
| `reviewer` | `AtlasReview!2026` | Human-in-the-loop approval/rejection of escalated proposals |
| `analyst` | `AtlasAnalyst!2026` | Simulation, optimization, risk, and agent runs |
| `viewer` | `AtlasViewer!2026` | Read-only dashboard & audit inspection |

## 8. Sample Scenarios

- `bull` — Sustained expansion, low volatility
- `bear` — Negative equity drift, elevated volatility
- `sideways` — Range-bound consolidation
- `high_volatility` — 2.1x volatility clustering
- `crash` — Multi-day -22% shock window + correlation spike
- `recovery` — Early shock followed by V-shaped rebound
- `liquidity_stress` — Credit spread widening + 50 bps slippage friction

## 9. Dashboard Pages

1. **Executive Overview** (`/`) — AUM, return, volatility, high-risk count, pending reviews, tier chart, live agent feed
2. **Client Portfolios** (`/clients`) — Search/filter/sort all 50 clients + drill-down allocation, performance, risk & transactions
3. **Market Intelligence** (`/market`) — 6-asset price chart, correlation matrix, scenario & seed controls
4. **Multi-Agent Center** (`/agents`) — Live 6-agent statuses, single/50-client LangGraph runner, event history
5. **Portfolio Optimization** (`/optimization`) — CVXPY solver, before/after bar chart, compliance verify & execute buttons
6. **Risk Intelligence** (`/risk`) — VaR/CVaR, Max Drawdown, HHI, liquidity, active alerts
7. **Compliance Center** (`/compliance`) — Outcome counts, policy versions, violation evidence
8. **Transaction Center** (`/transactions`) — Executed ledger with authorization IDs and idempotency keys
9. **Human Review Center** (`/reviews`) — Escalated proposals with full context & non-overridable hard constraints
10. **Audit Explorer** (`/audit`) — SHA-256 hash-chained log + one-click integrity verification
11. **System Health** (`/system`) — API p50/p95/p99 latency, queue depth, DB & Redis health

## 10. Testing & Benchmarks

```bash
make test       # Runs 44 unit, integration, invariant, adversarial & concurrency tests
make lint       # Runs ruff check + TypeScript/Vite production build
make benchmark  # Runs headless Locust load test against live backend
```

## 11. Security, Limitations & Future Improvements

- **Security**: JWT Bearer auth, bcrypt password hashing, RBAC route guards, client-scoped data isolation, deterministic compliance gate, OCC + idempotency keys, SHA-256 audit log chaining.
- **Limitations & Future Work**: Documented in [known_limitations.md](docs/known_limitations.md) — next milestones include Redis indicator caching, PostgreSQL + multi-worker Celery/Kafka deployment, and external WORM audit hash anchoring.
