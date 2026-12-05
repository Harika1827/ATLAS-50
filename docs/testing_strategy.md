# ATLAS-50 Testing Strategy

## 1. Multi-Layered Verification Pyramid

| Layer | Directory | Purpose | Tools |
|---|---|---|---|
| **Unit Tests** | `tests/unit/` | Numerical accuracy of returns, volatility, Sharpe, Max Drawdown, VaR/CVaR, HHI, liquidity ratio, reproducible correlated market simulator, CVXPY solver & infeasible handling, rebalance cooldowns | `pytest` |
| **Integration Tests** | `tests/integration/` | Full FastAPI lifecycle, 50-client deterministic seeding, JWT/RBAC authorization (`admin`, `reviewer`, `analyst`, `viewer`), LangGraph 6-agent pipeline, scenario switching, audit verification | `pytest`, `TestClient` |
| **System Invariant & Property Tests** | `tests/invariants/` | Direct verification of all 15 invariants (`INV-01`..`INV-15`) plus `Hypothesis` property-based fuzzing of `DeterministicPolicyEngine` against negative cash | `pytest`, `hypothesis` |
| **Adversarial & Failure-Injection Tests** | `tests/adversarial/` | Market crash, asset price spike, extreme volatility, missing market data, conflicting client restrictions, malformed solver weights, negative quantities, excessive exposure, restricted asset purchase, insufficient cash, oversell, reviewer hard-override prevention, agent timeout & safe recovery, DB interruption rollback, Redis unavailability fallback, SHA-256 audit tampering detection | `pytest` |
| **Concurrency & Race Tests** | `tests/concurrency/` | Simultaneous execution requests against the same portfolio (`ThreadPoolExecutor` + OCC + idempotency) and concurrent multi-client LangGraph orchestration across isolated sessions | `pytest`, `ThreadPoolExecutor` |
| **Load & Scalability Tests** | `load_tests/locustfile.py` | End-to-end throughput & latency percentiles (p50/p95/p99) under simulated concurrent users across retrieval, optimization, risk, execution, analytics, and market stepping | `locust` |

## 2. Regression Discipline
- Every bug uncovered during testing (e.g. `SessionLocal.configure` binding across modules, `ExecutionEngine` flush ordering before `reconcile_portfolio`, `XGBoost` OpenMP fallback on macOS) produces a corresponding automated regression check in `tests/`.
- No test uses fabricated assertions or skipped core safety checks.
