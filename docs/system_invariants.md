# ATLAS-50 System Invariants & Verification Matrix

Every invariant below is an enforceable software guarantee backed by runtime checks AND automated tests in `tests/invariants/` and `tests/adversarial/`.

## Core 15 System Invariants

| # | Invariant | Enforcement Mechanism | Verification Test |
|---|---|---|---|
| **INV-01** | **All 50 client portfolios remain strictly isolated** | Scoped DB queries by `client_id`; agent context extracts single-client slice only | `test_client_isolation` |
| **INV-02** | **Every portfolio allocation satisfies its configured constraints** | Initialization validator + CVXPY constraints + Compliance Gateway check | `test_initial_and_optimized_constraints` |
| **INV-03** | **No restricted asset can be purchased** | Optimizer sets `weight[restricted] == 0`; Compliance Gateway hard-rejects (`REJECT`); Execution revalidates | `test_restricted_asset_blocked` |
| **INV-04** | **No transaction executes without authorization** | `ExecutionEngine` requires linked `ComplianceDecision(outcome="ALLOW")` (or approved `HumanReview` on `ESCALATE` with no hard failures) | `test_unapproved_proposal_rejected_at_execution` |
| **INV-05** | **A rejected transaction cannot be executed** | `ExecutionEngine` rejects any proposal with `status == "REJECTED"` or `decision.outcome == "REJECT"` | `test_rejected_proposal_cannot_execute` |
| **INV-06** | **Duplicate transaction requests do not create duplicate executions** | `UNIQUE(idempotency_key)` + proposal terminal state `EXECUTED` + atomic check | `test_idempotent_duplicate_execution` |
| **INV-07** | **Cash balances cannot become negative** | `Decimal` cash check pre-trade + atomic DB update verifying `cash_balance >= 0` | `test_negative_cash_prevented` |
| **INV-08** | **Holdings cannot become negative** | Sell quantity <= owned `holding.quantity` verified atomically inside transaction | `test_oversell_negative_holdings_prevented` |
| **INV-09** | **Portfolio balances must reconcile** | `reconcile_portfolio()`: `cash_balance + sum(quantity * price) == total_value` within `Decimal("0.01")` | `test_portfolio_balance_reconciliation` |
| **INV-10** | **Every executed transaction has an audit record** | `ExecutionEngine` writes `AUDIT(EXECUTION)` in the same DB transaction as ledger & holdings update | `test_every_execution_has_audit_record` |
| **INV-11** | **Every decision references the correct policy version** | `ComplianceDecision.policy_version` FK/reference to active `CompliancePolicy` | `test_decision_policy_version_recorded` |
| **INV-12** | **Failed optimization never generates an executable proposal** | Non-optimal solver status (`INFEASIBLE`, `SOLVER_ERROR`) sets `proposal.status = "FAILED"` and `proposed_trades = []` | `test_failed_optimization_non_executable` |
| **INV-13** | **Concurrent operations do not produce conflicting portfolio state** | Optimistic Concurrency Control (`version`) + row/transaction locking + thread stress tests | `test_concurrent_execution_race_safety` |
| **INV-14** | **Agent failure must not bypass compliance** | LangGraph routes errors to `MonitoringRecoveryAgent` or `FAILED`; never skips `ComplianceGateway` node | `test_agent_failure_cannot_bypass_compliance` |
| **INV-15** | **Unverified proposals remain unexecuted** | Proposals in `PENDING`, `DRAFT`, `ESCALATED` (unapproved) states are rejected by `ExecutionEngine` | `test_unverified_proposal_cannot_execute` |

---

## Adversarial Scenarios Matrix

1. Sudden market crash (`-25%` shock) -> Risk alerts trigger; drawdown limits checked; compliance blocks unsafe buys.
2. Asset price spike (`+40%`) -> Drift triggers rebalance sell proposal within bounds.
3. Extreme volatility -> Optimization shifts toward low-vol/cash within client bounds.
4. Missing market data -> Simulator/Optimizer returns controlled failure; no trade executed.
5. Incorrect client restrictions (conflicting bounds, e.g., all non-cash restricted + low liquidity) -> Caught at constraint validation & solver `INFEASIBLE` handling.
6. Malformed optimization output (NaN, weights != 1.0, negative weight) -> Rejected by schema & Gateway check #9.
7. Negative transaction quantity -> Rejected by Pydantic & Gateway.
8. Excessive allocation proposal (> `max_single_asset_exposure`) -> Rejected by Gateway check #5.
9. Restricted asset purchase -> Hard `REJECT` by Gateway check #6.
10. Insufficient cash -> Hard `REJECT` by Gateway check #4.
11. Duplicate transaction submission -> Returns idempotent existing result without second fill.
12. Concurrent execution requests -> Only 1 succeeds; others get conflict/already-executed response; balances stay exact.
13. Agent timeout -> Orchestrator catches timeout, records `agent_runs` failure, triggers recovery without executing unverified trades.
14. Database interruption -> Rollback ensures zero partial state between holdings, cash, and transactions.
15. Redis unavailability -> Graceful fallback to in-memory lock/cache; reported truthfully in `/health`.
16. Corrupted audit records -> `POST /api/v1/audit/verify` detects modified, deleted, or reordered rows immediately.
