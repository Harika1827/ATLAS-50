# ATLAS-50 Performance & Scalability Benchmark Report

## 1. Test Environment & Dataset Configuration

| Parameter | Observed Value |
|---|---|
| **Host Hardware** | Apple M2 (ARM64, 8 CPU cores, 8 GiB RAM) |
| **Operating System** | macOS (`Darwin 25.6.0 arm64`) |
| **Python Runtime** | Python `3.12.14` (`.venv`), Uvicorn single worker |
| **Database Engine** | SQLite (WAL mode, `NUMERIC(18, 6)` precision) |
| **Dataset Size** | 50 synthetic clients, 6 assets, 504 trading days (`3,024` `market_prices` rows), active policy `v1.0.0` |
| **Load Generator** | `locust 2.32.5` (`load_tests/locustfile.py`) |
| **Locust Configuration** | 12 concurrent simulated users, spawn rate 4 users/sec, duration 15 seconds |

---

## 2. Measured Locust API Load Results

Command executed against live Uvicorn server (`127.0.0.1:8011`):
```bash
.venv/bin/locust -f load_tests/locustfile.py --headless -u 12 -r 4 -t 15s --host http://127.0.0.1:8011
```

| Operation | Requests | Failures | Error Rate | p50 (ms) | p95 (ms) | p99 (ms) | RPS |
|---|---:|---:|---:|---:|---:|---:|---:|
| `POST /api/v1/auth/login` | 12 | 0 | 0.00% | 110 | 200 | 200 | 0.86 |
| `GET /api/v1/clients/{id}/portfolio` | 34 | 0 | 0.00% | 30 | 52 | 52 | 2.42 |
| `GET /api/v1/portfolios?limit=50` | 35 | 0 | 0.00% | 86 | 170 | 170 | 2.50 |
| `POST /api/v1/portfolios/{id}/optimize` | 19 | 0 | 0.00% | 740 | 3,100 | 3,100 | 1.35 |
| `POST /api/v1/risk/analyze` | 9 | 0 | 0.00% | 750 | 2,800 | 2,800 | 0.64 |
| `GET /api/v1/risk/overview` | 9 | 0 | 0.00% | 100 | 220 | 220 | 0.64 |
| `POST /api/v1/compliance/verify` | 4 | 0 | 0.00% | 40 | 53 | 53 | 0.29 |
| `POST /api/v1/transactions/execute` | 3 | 0 | 0.00% | 79 | 100 | 100 | 0.21 |
| `GET /api/v1/analytics/compliance` | 25 | 0 | 0.00% | 8 | 13 | 13 | 1.78 |
| `GET /api/v1/analytics/overview` | 26 | 0 | 0.00% | 150 | 250 | 260 | 1.85 |
| `GET /api/v1/analytics/performance` | 25 | 0 | 0.00% | 63 | 190 | 220 | 1.78 |
| `GET /api/v1/market/prices` | 18 | 0 | 0.00% | 2,100 | 3,100 | 3,100 | 1.28 |
| `POST /api/v1/market/simulation/start` | 18 | 0 | 0.00% | 340 | 500 | 500 | 1.28 |
| **Aggregated** | **241** | **0** | **0.00%** | **93** | **2,600** | **3,100** | **17.19** |

---

## 3. Sequential vs. Concurrent Orchestration Comparison

Measured over 20 isolated clients (`client_id` 1..20) executing the full LangGraph dry-run pipeline (`MarketIntelligence` -> `PortfolioOptimization` -> `RiskAssessment` -> `ComplianceVerification` -> `AuditLog`):

- **Sequential (1 worker)**: `2.270 s` (~113.5 ms/client)
- **Concurrent (`ThreadPoolExecutor`, 8 workers)**: `5.018 s` (0.45x relative speedup)
- **Process RSS Memory**: `227.0 MB` -> `207.1 MB`

### Engineering Diagnosis & Scaling Limitations
1. **SQLite Single-Writer Lock Contention**: Every orchestration step writes `AgentEvent`, `OptimizationProposal`, `RiskAssessment`, `ComplianceDecision`, and `AuditLog` records. Under SQLite WAL mode, concurrent threads contend on the single file writer lock, negating parallel compute gains.
2. **Python GIL + CVXPY/SCS Overhead**: Multi-threading CPU-bound convex optimization (`CVXPY`) in a single Python process shares the GIL.
3. **Market Indicator Recomputation**: `GET /api/v1/market/prices` recomputes rolling indicators and correlation over 3,024 price points per request (`p50 = 2,100 ms`), making Redis response caching the highest-leverage optimization.
4. **Production Scaling Path**: Deploying `docker-compose.yml` with **PostgreSQL 16** (MVCC row-level locking + connection pooling), **Redis** (cached market indicators & distributed locks), and **multi-process Uvicorn/Celery/Kafka workers** removes both SQLite write contention and GIL bottlenecks.
