# ATLAS-50 System Architecture

## 1. Executive Summary & Requirements Analysis

**ATLAS-50** (Autonomous Multi-Agent Portfolio Intelligence, Risk Optimization and Zero-Breach Compliance Orchestration Platform) is a simulated institutional wealth-management platform designed to manage **50 independent synthetic client portfolios** over a **24-month (504 trading days) investment horizon**.

### Core Design Principles
1. **Strict Client Isolation**: Every client portfolio operates in an isolated constraint boundary (`client_constraints`). No agent, optimizer, or API query can leak holdings, cash, or mandate rules across clients.
2. **Deterministic Hard Controls**: AI/ML agents generate signals, optimizations, and explanations, **never** final compliance authorization. A deterministic `PolicyEngine` and `PreTradeAuthorizationGateway` enforce all hard financial constraints.
3. **Real Mathematical Computation**: Portfolio optimization uses `CVXPY` convex optimization; risk metrics use empirical historical simulation and parametric statistics; market simulation uses a correlated multivariate stochastic model (Cholesky-decomposed GBM + regime-switching jump diffusion).
4. **Zero-Breach Execution Safety**: Atomic database transactions, `Decimal` (`NUMERIC(18, 6)`) monetary arithmetic, idempotency keys, optimistic concurrency control (`version`), and pre-execution revalidation prevent negative cash, negative holdings, duplicate execution, or stale-state races.
5. **Tamper-Evident Auditability**: Every decision and state transition is appended to a SHA-256 hash-chained `audit_logs` ledger with verifiable chain integrity.
6. **Local-First, Zero-Paid-API Baseline**: Runs completely locally without paid external LLM APIs, using deterministic agent pipelines orchestrated via `LangGraph` (with optional pluggable LLM narration when configured) and supporting both PostgreSQL/Redis/Kafka (Docker/prod) and SQLite/in-memory fallback (local development).

---

## 2. Major Components

| Component | Module Path | Responsibility |
|---|---|---|
| **API & Auth Layer** | `backend/app/api/`, `backend/app/core/security.py` | FastAPI routers, JWT/RBAC (`admin`, `reviewer`, `analyst`, `viewer`), Pydantic validation, rate-safe pagination |
| **Client Profile Engine** | `backend/app/database/models.py`, `backend/app/api/clients.py` | Manages 50 synthetic clients across `CONSERVATIVE`, `MODERATE`, `AGGRESSIVE` mandates with independent constraints |
| **Market Simulation Engine** | `backend/app/market/` | 6 asset classes, 504-day correlated multi-regime simulator (7 scenarios), technical & risk indicators |
| **Multi-Agent AI Orchestrator** | `backend/app/agents/orchestrator.py` | LangGraph `StateGraph` coordinating 6 scoped agents with timeouts, retries, human-review checkpoints, and recovery |
| **Quantitative Optimization Engine** | `backend/app/portfolio/optimizer.py`, `rebalancer.py` | CVXPY solver (Min-Variance, Max-Sharpe/Risk-Adjusted, Risk-Constrained, Target Rebalance) with transaction cost penalties |
| **Financial Risk Engine** | `backend/app/risk/` | Volatility, Sharpe, Max Drawdown, Historical/Parametric VaR, CVaR (Expected Shortfall), HHI Concentration, Correlation, Liquidity Ratio |
| **Deterministic Compliance Gateway** | `backend/app/compliance/` | 12-point pre-trade verification, policy versioning, `ALLOW` / `REJECT` / `ESCALATE` / `PENDING` outcomes, pre-execution revalidation |
| **Execution & Reconciliation Engine** | `backend/app/execution/` | Idempotent simulated fills, atomic cash/holdings updates, optimistic locking, invariant reconciliation (`Cash + Assets = Total`) |
| **Audit & Recovery Services** | `backend/app/audit/`, `backend/app/services/` | SHA-256 hash-chained ledger, chain verification endpoint, dead-letter/stale-run recovery, system health telemetry |
| **Institutional Dashboard** | `frontend/src/` | 11-page React 18 + TypeScript + Tailwind + Recharts dark-navy institutional UI connected to live backend APIs |

---

## 3. High-Level Architecture Diagram

```
+-----------------------------------------------------------------------------------+
|                        REACT INSTITUTIONAL DASHBOARD (11 Pages)                   |
|   Overview | Clients | Market | Agents | Optimization | Risk | Compliance | ...   |
+-----------------------------------------+-----------------------------------------+
                                          | HTTPS / REST (JWT + RBAC)
                                          v
+-----------------------------------------------------------------------------------+
|                            FASTAPI APPLICATION SERVER                             |
|  Auth/RBAC Middleware | Rate/Validation | OpenAPI | Health & Metrics (/metrics)   |
+------+-------------+-------------+-------------+--------------+-------------+-----+
       |             |             |             |              |             |
       v             v             v             v              v             v
+------------+ +-----------+ +-----------+ +-----------+ +------------+ +-----------+
| Client     | | Market    | | Portfolio | | Risk      | | Compliance | | Audit &   |
| Profile    | | Simulator | | Optimizer | | Engine    | | Gateway    | | Review    |
| Engine     | | (6 Assets,| | (CVXPY +  | | (VaR/CVaR,| | (12-Check  | | (SHA-256  |
| (50 Clients| | 7 Regimes)| | Rebalance)| | Drawdown) | | Policy Eng)| | Chain)    |
+-----+------+ +-----+-----+ +-----+-----+ +-----+-----+ +-----+------+ +-----+-----+
      |              |             |             |             |              |
      +--------------+-------------+------+------+-------------+--------------+
                                          |
                                          v
+-----------------------------------------------------------------------------------+
|                     LANGGRAPH MULTI-AGENT ORCHESTRATOR                            |
|                                                                                   |
|  [1. Market Intelligence Agent] ---> [2. Portfolio Optimization Agent]            |
|                 |                                     |                           |
|                 v                                     v                           |
|  [6. Monitoring & Recovery Agent]    [3. Risk Assessment Agent]                   |
|                 ^                                     |                           |
|                 |                                     v                           |
|  [5. Execution Agent] <--- [Human Review] <--- [4. Compliance Agent + Gateway]    |
|   (Approved Only)          (If ESCALATE)        (Deterministic Hard Policy)       |
+-----------------------------------------+-----------------------------------------+
                                          |
                    +---------------------+---------------------+
                    v                                           v
+---------------------------------------+   +---------------------------------------+
|  TRANSACTIONAL DATA STORE (ACID)      |   |  CACHE / EVENT BUS                    |
|  PostgreSQL 16 (Prod) / SQLite (Dev)  |   |  Redis (Locks/Cache) + Optional Kafka |
|  18 Tables, NUMERIC(18,6), OCC Lock   |   |  Graceful In-Memory Fallback Mode     |
+---------------------------------------+   +---------------------------------------+
```

---

## 4. Multi-Agent Workflow & Scoping Rules

1. **Market Event Ingestion**: Market Simulator advances or switches scenario -> emits a `MarketEvent` (`scenario`, `day_index`, `affected_assets`).
2. **Client Scoping**: Orchestrator selects target client(s) and creates an isolated `ClientScopedContext` containing **only** that `client_id`'s constraints, cash, and holdings. Cross-client reads are prohibited in agent state schemas.
3. **Market Intelligence Node (`MarketIntelligenceAgent`)**: Computes rolling volatility, regime classification (Z-score + ML/XGBoost regime classifier trained on synthetic regime features), and anomaly flags. **Read-only; cannot propose or execute trades.**
4. **Portfolio Optimization Node (`PortfolioOptimizationAgent`)**: Solves convex optimization (`CVXPY`) against `client_constraints`. If solver fails (`INFEASIBLE`, `UNBOUNDED`, numerical error), returns controlled `FAILED` status and halts the branch (never emits an executable proposal).
5. **Risk Assessment Node (`RiskAssessmentAgent`)**: Evaluates post-trade simulated portfolio volatility, 95%/99% Historical VaR, CVaR, Max Drawdown, HHI concentration, and liquidity ratio.
6. **Compliance Verification Node (`ComplianceAgent` + `PreTradeAuthorizationGateway`)**: Deterministic 12-point verification produces `ALLOW`, `REJECT`, `ESCALATE`, or `PENDING`. Agent text only explains violations; it cannot flip `REJECT` to `ALLOW`.
7. **Human-in-the-Loop Checkpoint (Conditional)**: If `ESCALATE`, workflow persists state and pauses for an authenticated `reviewer`/`admin` decision. Even a human reviewer **cannot** override an absolute hard constraint violation (e.g., restricted asset or negative cash).
8. **Execution Node (`ExecutionAgent`)**: Revalidates authorization, idempotency key, cash, and holdings inside an atomic DB transaction; executes simulated fills; updates `portfolios`, `holdings`, and `transactions`.
9. **Audit & Recovery (`AuditManager`, `MonitoringRecoveryAgent`)**: Appends SHA-256 hash-chained records at every transition; monitors stale/failed runs and safely retries idempotent non-executed steps only.

---

## 5. Dependency Map

- **Core Backend**: `fastapi`, `uvicorn[standard]`, `pydantic>=2.7`, `pydantic-settings`, `sqlalchemy>=2.0`, `alembic`, `python-jose[cryptography]`, `passlib[bcrypt]`, `httpx`
- **Quantitative & ML**: `numpy`, `pandas`, `scipy`, `cvxpy`, `scikit-learn`, `xgboost`, `langgraph`, `langchain-core`
- **Infra & Drivers**: `psycopg[binary]`, `redis`, `kafka-python-ng` (optional mode)
- **Testing & Load**: `pytest`, `pytest-asyncio`, `hypothesis`, `locust`
- **Frontend**: `react`, `react-dom`, `typescript`, `vite`, `tailwindcss`, `recharts`, `axios`, `react-router-dom`, `lucide-react`

---

## 6. Threat Model & Security Risks

| Risk | Mitigation |
|---|---|
| **Cross-Client Data Leakage** | Mandatory `client_id` scoping in service queries, agent state isolation tests, RBAC enforcement on client endpoints |
| **LLM / Agent Prompt Injection or Constraint Bypass** | Deterministic `PolicyEngine` sits outside agent reasoning; AI agents cannot write to `transactions` or override `REJECT` decisions |
| **Race Conditions / Double Spend** | `SELECT ... FOR UPDATE` (Postgres) / `BEGIN IMMEDIATE` + Optimistic Concurrency `version` column + unique `idempotency_key` on `transactions` |
| **Floating-Point Drift in Balances** | `Decimal` (`NUMERIC(18, 6)`) for all cash, quantities, prices, costs, and portfolio valuations; automated reconciliation check |
| **Audit Log Tampering** | Append-only application pattern (no UPDATE/DELETE APIs), canonical JSON SHA-256 hash chaining (`previous_hash` -> `current_hash`), verification endpoint |
| **Human Reviewer Privilege Abuse** | RBAC restricts review actions to `reviewer`/`admin`; hard constraint re-check prevents approving restricted-asset or insolvent trades |
| **Credential Exposure** | `.env.example` placeholders only; `pydantic-settings` reads env vars; no secrets hardcoded or logged |
