# ATLAS-50 Database Design

## 1. Storage Strategy & Precision Rules

- **Primary Production Engine**: PostgreSQL 16 (`psycopg` driver) via SQLAlchemy 2.0 ORM.
- **Local Development / Test Engine**: SQLite (`sqlite:///./atlas50.db` or `:memory:`) with `PRAGMA foreign_keys=ON` when `DATABASE_URL` points to SQLite, preserving identical SQLAlchemy `Numeric(18, 6)` -> `Decimal` semantics.
- **Financial Arithmetic Rule**: All monetary balances, quantities, execution prices, transaction costs, and weights stored in database tables use `NUMERIC(18, 6)` (or `NUMERIC(10, 6)` for portfolio weights/ratios) and Python `decimal.Decimal` — never binary `float` for accounting state.
- **Concurrency Control**:
  - `portfolios.version` and `holdings.version` enforce Optimistic Concurrency Control (OCC).
  - Transactional execution uses `with_for_update()` on PostgreSQL and serialized write transactions (`BEGIN IMMEDIATE`) + `version` check on SQLite.

---

## 2. Entity-Relationship Overview (18 Tables)

1. `roles` — RBAC role definitions (`admin`, `reviewer`, `analyst`, `viewer`).
2. `users` — Authenticated platform operators linked to `roles`.
3. `clients` — 50 synthetic institutional/HNW clients (`client_code`, `name`, `risk_category`, `objective`, `horizon_months`, `created_at`).
4. `client_constraints` — 1:1 isolated investment mandate per client (`max_single_asset_exposure`, `min_liquidity_ratio`, `max_drawdown_limit`, `restricted_assets` JSON, `permitted_assets` JSON, `tx_cost_bps`, `rebalance_threshold`, `max_transaction_value`).
5. `assets` — 6 supported asset classes (`EQ_IDX`, `GOV_BOND`, `CORP_BOND`, `GOLD`, `CASH_EQ`, `BROAD_ETF`) with base drift, volatility, liquidity tier, and asset category.
6. `market_prices` — Simulated daily OHLC/close prices, daily simple/log returns, rolling volatility, and regime tags (`(asset_id, sim_day, scenario)` unique index).
7. `portfolios` — 1:1 portfolio state per client (`initial_capital`, `cash_balance`, `total_value`, `unrealized_pnl`, `last_rebalanced_at`, `version`).
8. `holdings` — Client asset positions (`(portfolio_id, asset_id)` unique constraint, `quantity`, `average_cost`, `market_value`, `weight`, `version`).
9. `agent_runs` — LangGraph orchestration run metadata (`run_id`, `client_id`, `trigger_type`, `status`, `current_node`, `retry_count`, `started_at`, `completed_at`, `error_message`).
10. `agent_events` — Granular per-agent step telemetry (`run_id`, `agent_name`, `client_id`, `status`, `latency_ms`, `input_summary`, `output_payload`, `created_at`).
11. `optimization_proposals` — CVXPY optimization outputs (`proposal_id`, `client_id`, `run_id`, `objective`, `solver_status`, `current_weights`, `proposed_weights`, `proposed_trades`, `expected_return`, `expected_volatility`, `estimated_tx_cost`, `status`, `expires_at`, `idempotency_key`).
12. `risk_assessments` — Empirical/parametric risk snapshots (`assessment_id`, `client_id`, `proposal_id`, `volatility`, `sharpe_ratio`, `max_drawdown`, `var_95`, `cvar_95`, `hhi_concentration`, `liquidity_ratio`, `correlation_risk`, `alert_level`).
13. `compliance_policies` — Versioned deterministic policy rules (`policy_version`, `is_active`, `rules_json`, `created_at`).
14. `compliance_decisions` — Gateway verdict records (`decision_id`, `proposal_id`, `client_id`, `policy_version`, `outcome` [`ALLOW`|`REJECT`|`ESCALATE`|`PENDING`], `checks_passed`, `violations`, `explanation`, `decided_at`).
15. `transactions` — Simulated execution ledger (`transaction_id`, `client_id`, `proposal_id`, `authorization_id`, `asset_id`, `side`, `quantity`, `execution_price`, `gross_amount`, `transaction_cost`, `net_amount`, `idempotency_key` UNIQUE, `status`, `executed_at`).
16. `human_reviews` — Reviewer audit trail (`review_id`, `proposal_id`, `client_id`, `reviewer_id`, `action` [`APPROVE`|`REJECT`], `comment`, `reviewed_at`).
17. `audit_logs` — Tamper-evident append-only SHA-256 hash-chained log (`id` sequential PK, `record_id` UUID, `sequence_number` UNIQUE, `previous_hash`, `current_hash`, `event_type`, `client_id`, `proposal_id`, `actor`, `decision`, `policy_version`, `evidence_json`, `created_at`).
18. `system_health_events` — Worker/agent/DB/Redis health & queue depth telemetry (`event_id`, `component`, `status`, `latency_ms`, `details_json`, `created_at`).

---

## 3. Key Constraints & Indexes

- **Unique Constraints**:
  - `users.username`, `users.email`, `roles.name`
  - `clients.client_code`, `assets.symbol`
  - `client_constraints.client_id`, `portfolios.client_id`
  - `holdings(portfolio_id, asset_id)`
  - `market_prices(asset_id, scenario, sim_day)`
  - `optimization_proposals.idempotency_key`
  - `transactions.idempotency_key`
  - `compliance_policies.policy_version`
  - `audit_logs.sequence_number`, `audit_logs.record_id`
- **Foreign Key Integrity**:
  - All child tables reference `clients.id`, `portfolios.id`, `assets.id`, `optimization_proposals.id`, `compliance_decisions.id`, and `users.id` with strict `ON DELETE RESTRICT` on financial/audit tables so executed history cannot be orphaned.
- **Performance Indexes**:
  - `ix_market_prices_scenario_day` on `market_prices(scenario, sim_day)`
  - `ix_transactions_client_executed` on `transactions(client_id, executed_at)`
  - `ix_audit_logs_client_seq` on `audit_logs(client_id, sequence_number)`
  - `ix_agent_runs_status` on `agent_runs(status, started_at)`
  - `ix_compliance_decisions_outcome` on `compliance_decisions(outcome, decided_at)`

---

## 4. Migration Strategy

- Managed via Alembic (`backend/app/database/migrations/`) targeting `Base.metadata` in `backend/app/database/models.py`.
- Initial bootstrap also supports `init_db()` + deterministic seeding (`seed_all()`) for zero-friction local startup and isolated test fixtures.
