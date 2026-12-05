"""Integration tests verifying end-to-end APIs, RBAC, LangGraph orchestrator, and human review."""


def test_50_clients_seeded_and_ready(client, admin_headers):
    ready = client.get("/ready")
    assert ready.status_code == 200
    assert ready.json()["seeded_clients"] == 50

    resp = client.get("/api/v1/clients?limit=100", headers=admin_headers)
    assert resp.status_code == 200
    data = resp.json()
    assert data["total"] == 50
    assert len(data["items"]) == 50


def test_rbac_enforcement(client, viewer_headers, analyst_headers, reviewer_headers):
    # Viewer cannot mutate market scenario or run agents
    r1 = client.post("/api/v1/market/simulation/pause", headers=viewer_headers)
    assert r1.status_code == 403

    r2 = client.post("/api/v1/clients", json={}, headers=analyst_headers)
    assert r2.status_code == 403

    # Unauthenticated access rejected
    r3 = client.get("/api/v1/clients")
    assert r3.status_code == 401

    # Reviewer can inspect pending reviews
    r4 = client.get("/api/v1/reviews/pending", headers=reviewer_headers)
    assert r4.status_code == 200


def test_full_langgraph_multi_agent_pipeline_and_audit(client, analyst_headers, admin_headers):
    # Run LangGraph orchestrator on client 2 (dry_run=False, auto_execute=True)
    resp = client.post(
        "/api/v1/agents/run",
        json={"client_id": 2, "objective": "risk_constrained", "dry_run": False, "auto_execute": True},
        headers=analyst_headers,
    )
    assert resp.status_code == 200, resp.text
    res = resp.json()["result"]
    assert res["client_id"] == 2
    assert res["final_status"] in ("COMPLETED", "AWAITING_REVIEW")

    # Verify agent activity & status populated
    st = client.get("/api/v1/agents/status", headers=admin_headers)
    assert st.status_code == 200
    assert len(st.json()["agents"]) == 6

    # Verify audit hash chain valid
    audit_v = client.post("/api/v1/audit/verify", headers=admin_headers)
    assert audit_v.status_code == 200
    assert audit_v.json()["valid"] is True
    assert audit_v.json()["checked_records"] >= 4


def test_market_scenario_switch_and_rebalance_dry_run(client, analyst_headers):
    scen = client.post(
        "/api/v1/market/simulation/scenario",
        json={"scenario": "crash", "seed": 42, "horizon_days": 504},
        headers=analyst_headers,
    )
    assert scen.status_code == 200
    assert scen.json()["portfolios_revalued"] == 50

    rebal = client.post(
        "/api/v1/portfolios/3/rebalance",
        json={"objective": "target_rebalance", "dry_run": True, "force": True},
        headers=analyst_headers,
    )
    assert rebal.status_code == 200
    assert rebal.json()["status"] == "DRY_RUN"

    # Switch back to bull for clean baseline via reset endpoint
    reset_resp = client.post("/api/v1/market/simulation/reset", headers=analyst_headers)
    assert reset_resp.status_code == 200
    assert reset_resp.json()["simulation_state"]["scenario"] == "bull"
    assert reset_resp.json()["portfolios_revalued"] == 50

    prices_resp = client.get("/api/v1/market/prices", headers=analyst_headers)
    assert prices_resp.status_code == 200
    assert "market_alerts" in prices_resp.json()
    assert len(prices_resp.json()["market_alerts"]["risk_signals"]) >= 1
