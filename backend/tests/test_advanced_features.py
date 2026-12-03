"""Tests for ensemble breakdown, audit logs, telemetry CSV, shift report, and AI advisor."""

from tests.conftest import login_as


def test_ensemble_breakdown_audit_exports_and_ai_advisor(client):
    operator_hdrs = login_as(client, "operator", "Operator@1234")
    viewer_hdrs = login_as(client, "viewer", "Viewer@1234")

    # Warm up 12 normal ticks + 1 gas spike tick
    client.post(
        "/api/v1/telemetry/simulator/control",
        headers=operator_hdrs,
        json={"running": True, "scenario": "normal", "interval_seconds": 2.5},
    )
    for _ in range(12):
        assert client.post("/api/v1/telemetry/simulator/pulse", headers=operator_hdrs).status_code == 200

    client.post(
        "/api/v1/telemetry/simulator/control",
        headers=operator_hdrs,
        json={"running": True, "scenario": "gas_spike", "interval_seconds": 2.5},
    )
    spike_res = client.post("/api/v1/telemetry/simulator/pulse", headers=operator_hdrs).json()
    n1 = spike_res["generated"][0]
    exp = n1["explainability"]

    assert "detector_breakdown" in exp
    assert set(exp["detector_breakdown"].keys()) == {"isolation_forest", "pca_residual", "temporal_roc"}
    assert "domain_risk_index" in exp
    assert exp["detector_breakdown"]["temporal_roc"] > 0

    # Audit logs recorded simulator updates
    audit_resp = client.get("/api/v1/audit", headers=viewer_hdrs)
    assert audit_resp.status_code == 200
    logs = audit_resp.json()
    assert any(item["action"] == "SIMULATOR_UPDATED" for item in logs)

    # Telemetry CSV export
    tel_csv = client.get("/api/v1/telemetry/export.csv?node_id=node_1", headers=viewer_hdrs)
    assert tel_csv.status_code == 200
    assert "mq4_adc" in tel_csv.text
    assert "node_1" in tel_csv.text

    # Shift report markdown
    report = client.get("/api/v1/audit/shift-report.md", headers=viewer_hdrs)
    assert report.status_code == 200
    assert "CORE CUTTERS" in report.text

    # AI Diagnostic Co-Pilot (honest local fallback when no LLM API key is configured)
    ai_resp = client.post(
        "/api/v1/ai/analyze",
        headers=viewer_hdrs,
        json={"node_id": "node_1"},
    )
    assert ai_resp.status_code == 200
    ai_data = ai_resp.json()
    assert ai_data["mode"] == "local_deterministic"
    assert ai_data["provider"] == "Local diagnostic summary (no external AI service)"
    assert "SIMULATED" in ai_data["advisory"]
    assert len(ai_data["recommended_actions"]) >= 1


def test_commercial_node_provisioning_fleet_kpis_and_webhook(client):
    admin_hdrs = login_as(client, "admin", "Admin@1234")
    viewer_hdrs = login_as(client, "viewer", "Viewer@1234")

    # Public system info
    sys_info = client.get("/api/v1/nodes/system/info")
    assert sys_info.status_code == 200
    assert sys_info.json()["demo_mode"] is True

    # Provision node_3 as Admin (viewer blocked)
    payload = {
        "node_id": "node_3",
        "name": "Node 3 — Haulage Drift",
        "location_label": "Level 2 East",
        "profile": "environmental_gas",
    }
    assert client.post("/api/v1/nodes", headers=viewer_hdrs, json=payload).status_code == 403
    created = client.post("/api/v1/nodes", headers=admin_hdrs, json=payload)
    assert created.status_code == 201
    assert created.json()["node_id"] == "node_3"

    # Ingest live hardware packet for node_3
    ing = client.post(
        "/api/v1/telemetry/ingest",
        headers={"X-Device-Key": "core-cutters-dev-device-key"},
        json={
            "node_id": "node_3",
            "is_simulated": False,
            "readings": {"mq2_adc": 590, "temp_c": 26.4, "humidity_pct": 61.0},
        },
    )
    assert ing.status_code == 201

    fleet = client.get("/api/v1/telemetry/fleet", headers=viewer_hdrs).json()
    assert fleet["kpis"]["total_nodes"] == 3
    assert fleet["kpis"]["live_packets"] == 1
    assert fleet["latest"]["node_3"]["is_simulated"] is False

    # Webhook configuration persistence
    wh_upd = client.patch(
        "/api/v1/nodes/system/webhook",
        headers=admin_hdrs,
        json={
            "enabled": True,
            "url": "https://ntfy.sh/test-core-cutters-demo",
            "format": "ntfy",
            "min_severity": "CRITICAL",
        },
    )
    assert wh_upd.status_code == 200
    assert wh_upd.json()["enabled"] is True
    assert wh_upd.json()["min_severity"] == "CRITICAL"
