"""Locust load & scalability test suite for ATLAS-50 (Phase 18).

Covers:
1. Portfolio retrieval
2. Portfolio optimization
3. Risk analysis
4. Concurrent transaction submissions
5. Dashboard analytics
6. Market event processing
"""

import os
import random
import uuid

from locust import HttpUser, between, task


class Atlas50User(HttpUser):
    wait_time = between(0.2, 0.8)

    def on_start(self):
        username = os.getenv("LOCUST_USER", "analyst")
        password = os.getenv("LOCUST_PASSWORD", "AtlasAnalyst!2026")
        resp = self.client.post(
            "/api/v1/auth/login",
            json={"username": username, "password": password},
            name="/api/v1/auth/login",
        )
        if resp.status_code == 200:
            token = resp.json()["access_token"]
            self.headers = {"Authorization": f"Bearer {token}"}
        else:
            self.headers = {}

    @task(4)
    def portfolio_retrieval(self):
        cid = random.randint(1, 50)
        self.client.get("/api/v1/portfolios?limit=50", headers=self.headers, name="1_portfolio_list")
        self.client.get(f"/api/v1/clients/{cid}/portfolio", headers=self.headers, name="1_client_portfolio")

    @task(2)
    def portfolio_optimization(self):
        cid = random.randint(1, 50)
        self.client.post(
            f"/api/v1/portfolios/{cid}/optimize",
            json={"objective": "risk_constrained", "risk_aversion": 2.5},
            headers=self.headers,
            name="2_portfolio_optimize",
        )

    @task(2)
    def risk_analysis(self):
        cid = random.randint(1, 50)
        self.client.post(
            "/api/v1/risk/analyze",
            json={"client_id": cid},
            headers=self.headers,
            name="3_risk_analyze",
        )
        self.client.get("/api/v1/risk/overview", headers=self.headers, name="3_risk_overview")

    @task(1)
    def concurrent_transaction_pipeline(self):
        cid = random.randint(1, 50)
        opt = self.client.post(
            f"/api/v1/portfolios/{cid}/optimize",
            json={"objective": "min_variance"},
            headers=self.headers,
            name="4_tx_optimize",
        )
        if opt.status_code == 200:
            pid = opt.json().get("proposal", {}).get("proposal_id")
            if pid:
                ver = self.client.post(
                    "/api/v1/compliance/verify",
                    json={"proposal_id": pid},
                    headers=self.headers,
                    name="4_tx_verify",
                )
                if ver.status_code == 200 and ver.json().get("outcome") == "ALLOW":
                    self.client.post(
                        "/api/v1/transactions/execute",
                        json={"proposal_id": pid, "idempotency_key": f"LOC-{uuid.uuid4().hex[:10]}"},
                        headers=self.headers,
                        name="4_tx_execute",
                    )

    @task(3)
    def dashboard_analytics(self):
        self.client.get("/api/v1/analytics/overview", headers=self.headers, name="5_analytics_overview")
        self.client.get("/api/v1/analytics/performance", headers=self.headers, name="5_analytics_performance")
        self.client.get("/api/v1/analytics/compliance", headers=self.headers, name="5_analytics_compliance")

    @task(2)
    def market_event_processing(self):
        self.client.get("/api/v1/market/prices", headers=self.headers, name="6_market_prices")
        self.client.post(
            "/api/v1/market/simulation/start",
            json={"steps": 1},
            headers=self.headers,
            name="6_market_step",
        )
