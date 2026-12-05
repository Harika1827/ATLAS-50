# ATLAS-50 API Contract (v1)

## 1. Conventions & Envelope

- **Base Prefix**: `/api/v1` (except system probes `/health`, `/ready`, `/metrics`).
- **Authentication**: OAuth2 / JWT Bearer (`POST /api/v1/auth/login`) with RBAC roles:
  - `admin`: full system control, simulation control, client creation, review, audit verification.
  - `reviewer`: view all, run analysis, approve/reject escalated proposals.
  - `analyst`: view all, run simulations, optimizations, and risk analyses; cannot approve escalated reviews.
  - `viewer`: read-only access to dashboards and reports.
- **Standard Error Envelope**:
  ```json
  {
    "detail": "Human-readable error explanation",
    "error_code": "COMPLIANCE_REJECTED | INSUFFICIENT_CASH | ...",
    "timestamp": "2026-12-05T18:00:00Z"
  }
  ```
- **Pagination**: List endpoints accept `?limit=50&offset=0` (bounded `1 <= limit <= 500`) and return `{ "items": [...], "total": int, "limit": int, "offset": int }`.

---

## 2. Endpoint Specifications

### Authentication
- `POST /api/v1/auth/login` — Form/JSON credentials -> `{ "access_token", "token_type", "user": { "id", "username", "role" } }`.
- `GET /api/v1/auth/me` — Current authenticated user profile.

### Client APIs
- `GET /api/v1/clients` — Filter by `risk_category`, `search`, `sort_by`, `sort_dir`. Returns all 50 clients + summary portfolio values.
- `POST /api/v1/clients` (`admin`) — Create client + constraints + initialized compliant portfolio.
- `GET /api/v1/clients/{client_id}` — Detailed client profile & `client_constraints`.
- `PUT /api/v1/clients/{client_id}` (`admin`) — Update client metadata/constraints (validates against existing holdings).
- `GET /api/v1/clients/{client_id}/portfolio` — Client-isolated portfolio snapshot, cash, holdings, and reconciliation status.

### Market APIs
- `GET /api/v1/market/assets` — List 6 supported asset classes and metadata.
- `GET /api/v1/market/prices` — Query price series by `scenario`, `asset_symbol`, `start_day`, `end_day` + calculated indicators (returns, volatility, drawdown, moving averages, correlation matrix, regime, and `market_alerts` from `MarketIntelligenceAgent`).
- `POST /api/v1/market/simulation/start` (`admin`, `analyst`) — Advance or run simulation steps (`steps`).
- `POST /api/v1/market/simulation/pause` (`admin`, `analyst`) — Pause active market simulation state.
- `POST /api/v1/market/simulation/reset` (`admin`, `analyst`) — Reset simulation to baseline `bull` scenario (seed 42) and revalue all 50 portfolios.
- `POST /api/v1/market/simulation/scenario` (`admin`, `analyst`) — Switch/reset scenario (`bull`, `bear`, `sideways`, `high_volatility`, `crash`, `recovery`, `liquidity_stress`) with optional `seed`.

### Agent APIs
- `GET /api/v1/agents` — Definitions & capabilities of the 6 specialized agents.
- `GET /api/v1/agents/status` — Live availability, last run status, avg latency, error count per agent.
- `GET /api/v1/agents/activity` — Paginated `agent_events` and `agent_runs` workflow state.
- `POST /api/v1/agents/run` (`admin`, `analyst`) — Trigger LangGraph multi-agent orchestration for `client_id` (or batch of clients) with `objective`, `dry_run`, and optional `auto_execute`.

### Portfolio & Optimization APIs
- `GET /api/v1/portfolios` — List all 50 portfolios with AUM, return, drift, and status.
- `GET /api/v1/portfolios/{client_id}` — Full portfolio detail (holdings, weights, target drift, open proposals, recent transactions).
- `POST /api/v1/portfolios/{client_id}/optimize` (`admin`, `analyst`) — Run CVXPY mathematical optimization (`min_variance`, `max_sharpe`, `risk_constrained`, `target_rebalance`).
- `POST /api/v1/portfolios/{client_id}/rebalance` (`admin`, `analyst`) — Run autonomous rebalancing pipeline (`dry_run: bool`, `force: bool`).
- `GET /api/v1/portfolios/{client_id}/performance` — Historical portfolio value series, returns, benchmark comparison, drawdown.

### Risk APIs
- `POST /api/v1/risk/analyze` (`admin`, `analyst`) — Compute risk metrics (`client_id`, optional `proposal_id` for what-if pre-trade risk).
- `GET /api/v1/risk/overview` — Aggregate risk metrics across all 50 portfolios.
- `GET /api/v1/risk/alerts` — Active risk breaches/warnings (high volatility, drawdown near limit, high VaR, concentration).

### Compliance APIs
- `POST /api/v1/compliance/verify` (`admin`, `analyst`, `reviewer`) — Run deterministic 12-check `PreTradeAuthorizationGateway` on a `proposal_id`.
- `GET /api/v1/compliance/violations` — Paginated rejected/escalated checks with violated rule codes and evidence.
- `GET /api/v1/compliance/decisions` — All compliance decisions (`ALLOW`, `REJECT`, `ESCALATE`, `PENDING`) + policy versions.

### Transaction APIs
- `GET /api/v1/transactions` — Paginated ledger (`client_id`, `side`, `status` filters).
- `GET /api/v1/transactions/{transaction_id}` — Single transaction detail + authorization & audit references.
- `POST /api/v1/transactions/execute` (`admin`, `analyst`) — Execute an `ALLOW`ed (or approved `ESCALATE`d) proposal via `ExecutionAgent` with `idempotency_key`. Revalidates all hard constraints atomically.

### Human Review APIs
- `GET /api/v1/reviews/pending` — List proposals awaiting human review (`ESCALATE`) with full risk & compliance context.
- `POST /api/v1/reviews/{proposal_id}/approve` (`reviewer`, `admin`) — Approve eligible escalated proposal (`comment`, `execute_immediately`). Blocks if hard constraint violated.
- `POST /api/v1/reviews/{proposal_id}/reject` (`reviewer`, `admin`) — Reject proposal with mandatory `comment`.

### Audit APIs
- `GET /api/v1/audit` — Filterable SHA-256 hash-chained audit records (`client_id`, `event_type`, `proposal_id`).
- `POST /api/v1/audit/verify` — Recompute and verify entire SHA-256 hash chain; returns `valid: bool`, `checked_records`, and exact index/record of any tampering.

### Analytics APIs
- `GET /api/v1/analytics/overview` — Executive KPIs (total portfolios, AUM, overall return, avg volatility, high-risk count, pending reviews, approved/rejected tx counts, agent health).
- `GET /api/v1/analytics/performance` — Aggregate & risk-tier performance curves across the 24-month horizon.
- `GET /api/v1/analytics/agents` — Per-agent throughput, success rate, p50/p95 latency.
- `GET /api/v1/analytics/compliance` — Decision distribution, top violated rules, policy version breakdown.

### System Probes
- `GET /health` — Liveness probe + DB/Redis/EventBus status.
- `GET /ready` — Readiness probe verifying DB connectivity, seeded clients, and active policy.
- `GET /metrics` — Prometheus-style text or JSON operational metrics (request count, latencies, queue depth, failed events).
