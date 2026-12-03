"""End-to-end API tests: simulator -> anomaly alert -> acknowledge -> CSV export & node config."""

from tests.conftest import login_as


def test_end_to_end_simulation_alert_and_node_toggle(client):
    operator_hdrs = login_as(client, "operator", "Operator@1234")
    viewer_hdrs = login_as(client, "viewer", "Viewer@1234")

    # 1. Warm up 12 normal ticks via pulse
    client.post(
        "/api/v1/telemetry/simulator/control",
        headers=operator_hdrs,
        json={"running": True, "scenario": "normal", "interval_seconds": 2.5},
    )
    for _ in range(12):
        r = client.post("/api/v1/telemetry/simulator/pulse", headers=operator_hdrs)
        assert r.status_code == 200

    latest = client.get("/api/v1/telemetry/latest", headers=viewer_hdrs).json()
    assert latest["node_1"]["risk_level"] == "SAFE"
    assert latest["node_2"]["health"]["sensors"]["dht11"]["status"] == "NOT_INSTALLED"

    # 2. Switch to critical_combined scenario and generate consecutive pulses (hysteresis=2) -> alert created
    client.post(
        "/api/v1/telemetry/simulator/control",
        headers=operator_hdrs,
        json={"running": True, "scenario": "critical_combined", "interval_seconds": 2.5},
    )
    first_pulse = client.post("/api/v1/telemetry/simulator/pulse", headers=operator_hdrs).json()
    assert first_pulse["generated"][0]["risk_level"] == "CRITICAL"
    # Single spike frame is suppressed by consecutive-reading hysteresis
    assert client.get("/api/v1/alerts", headers=viewer_hdrs).json() == []

    pulse_resp = client.post("/api/v1/telemetry/simulator/pulse", headers=operator_hdrs).json()
    n1_out = pulse_resp["generated"][0]
    assert n1_out["risk_level"] == "CRITICAL"
    assert n1_out["is_simulated"] is True

    # 3. Verify alert list, acknowledge alert, and export CSV
    alerts = client.get("/api/v1/alerts", headers=viewer_hdrs).json()
    assert len(alerts) >= 1
    alert_id = alerts[0]["id"]
    assert alerts[0]["status"] == "OPEN"

    ack = client.patch(
        f"/api/v1/alerts/{alert_id}",
        headers=operator_hdrs,
        json={"status": "ACKNOWLEDGED", "resolution_note": "Checked simulated gas spike"},
    )
    assert ack.status_code == 200
    assert ack.json()["status"] == "ACKNOWLEDGED"
    assert ack.json()["acknowledged_by"] == "operator"

    csv_resp = client.get("/api/v1/alerts/export.csv", headers=viewer_hdrs)
    assert csv_resp.status_code == 200
    assert "core_cutters_alerts.csv" in csv_resp.headers["content-disposition"]
    assert "Checked simulated gas spike" in csv_resp.text

    # 4. Toggle Node 2 DHT11 from SENSOR_OFFLINE to ACTIVE and verify next pulse reads GOOD
    upd = client.patch(
        "/api/v1/nodes/node_2",
        headers=operator_hdrs,
        json={"sensors": {"dht11": "ACTIVE"}},
    )
    assert upd.status_code == 200
    assert upd.json()["sensors"]["dht11"] == "ACTIVE"

    pulse_after = client.post("/api/v1/telemetry/simulator/pulse", headers=operator_hdrs).json()
    n2_out = pulse_after["generated"][1]
    assert n2_out["health"]["sensors"]["dht11"]["status"] == "GOOD"
    assert n2_out["readings"]["temp_c"] is not None
