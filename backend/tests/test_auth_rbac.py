"""Tests for authentication, RBAC authorization, and device API key checks."""

from tests.conftest import login_as


def test_unauthenticated_access_blocked(client):
    assert client.get("/api/v1/telemetry/latest").status_code == 401
    assert client.get("/api/v1/alerts").status_code == 401
    assert client.get("/api/v1/nodes").status_code == 401


def test_invalid_login_rejected(client):
    resp = client.post("/api/v1/auth/login", json={"username": "admin", "password": "wrong"})
    assert resp.status_code == 401


def test_role_based_access_control(client):
    viewer_hdrs = login_as(client, "viewer", "Viewer@1234")
    operator_hdrs = login_as(client, "operator", "Operator@1234")
    admin_hdrs = login_as(client, "admin", "Admin@1234")

    # Viewer can read telemetry/alerts, but cannot mutate simulator, nodes, or users
    assert client.get("/api/v1/telemetry/latest", headers=viewer_hdrs).status_code == 200
    assert (
        client.post(
            "/api/v1/telemetry/simulator/control",
            headers=viewer_hdrs,
            json={"running": False, "scenario": "normal", "interval_seconds": 2.5},
        ).status_code
        == 403
    )
    assert client.get("/api/v1/auth/users", headers=viewer_hdrs).status_code == 403

    # Operator can control simulator & update nodes, but cannot manage users
    assert (
        client.post(
            "/api/v1/telemetry/simulator/control",
            headers=operator_hdrs,
            json={"running": False, "scenario": "gas_spike", "interval_seconds": 3.0},
        ).status_code
        == 200
    )
    assert client.get("/api/v1/auth/users", headers=operator_hdrs).status_code == 403

    # Admin can create and list users
    assert client.get("/api/v1/auth/users", headers=admin_hdrs).status_code == 200
    create_resp = client.post(
        "/api/v1/auth/users",
        headers=admin_hdrs,
        json={
            "username": "lab_tech",
            "full_name": "Lab Technician",
            "password": "Password123",
            "role": "operator",
        },
    )
    assert create_resp.status_code == 201
    assert create_resp.json()["role"] == "operator"
    new_user = create_resp.json()

    users = client.get("/api/v1/auth/users", headers=admin_hdrs).json()
    admin_id = next(account["id"] for account in users if account["username"] == "admin")
    self_role_change = client.patch(
        f"/api/v1/auth/users/{admin_id}",
        headers=admin_hdrs,
        json={"role": "viewer"},
    )
    assert self_role_change.status_code == 400

    updated = client.patch(
        f"/api/v1/auth/users/{new_user['id']}",
        headers=admin_hdrs,
        json={"role": "viewer", "is_active": False},
    )
    assert updated.status_code == 200
    assert updated.json()["role"] == "viewer"
    assert updated.json()["is_active"] is False

    too_long_password = client.post(
        "/api/v1/auth/users",
        headers=admin_hdrs,
        json={
            "username": "long_password",
            "full_name": "Long Password",
            "password": "x" * 73,
            "role": "viewer",
        },
    )
    assert too_long_password.status_code == 422


def test_node_configuration_rejects_invalid_sensor_and_threshold_changes(client):
    operator_hdrs = login_as(client, "operator", "Operator@1234")

    invalid_sensor = client.patch(
        "/api/v1/nodes/node_1",
        headers=operator_hdrs,
        json={"sensors": {"not_a_sensor": "ACTIVE"}},
    )
    assert invalid_sensor.status_code == 422

    invalid_thresholds = client.patch(
        "/api/v1/nodes/node_1",
        headers=operator_hdrs,
        json={"thresholds": {"warning_zscore": 8, "critical_zscore": 6}},
    )
    assert invalid_thresholds.status_code == 422


def test_device_ingest_requires_valid_key(client):
    payload = {
        "node_id": "node_2",
        "is_simulated": False,
        "readings": {"mq2_adc": 550, "temp_c": None, "humidity_pct": None},
    }
    assert client.post("/api/v1/telemetry/ingest", json=payload).status_code == 401
    assert (
        client.post(
            "/api/v1/telemetry/ingest",
            headers={"X-Device-Key": "wrong-key"},
            json=payload,
        ).status_code
        == 401
    )
    ok = client.post(
        "/api/v1/telemetry/ingest",
        headers={"X-Device-Key": "core-cutters-dev-device-key"},
        json=payload,
    )
    assert ok.status_code == 201
    assert ok.json()["is_simulated"] is False
    assert ok.json()["health"]["sensors"]["dht11"]["status"] == "NOT_INSTALLED"

    # When marked SENSOR_OFFLINE, repeated packets deduplicate to 1 OPEN offline alert
    operator_hdrs = login_as(client, "operator", "Operator@1234")
    assert (
        client.patch(
            "/api/v1/nodes/node_2",
            headers=operator_hdrs,
            json={"sensors": {"dht11": "SENSOR_OFFLINE"}},
        ).status_code
        == 200
    )
    first_offline = client.post(
        "/api/v1/telemetry/ingest",
        headers={"X-Device-Key": "core-cutters-dev-device-key"},
        json=payload,
    )
    assert first_offline.status_code == 201
    assert first_offline.json()["health"]["sensors"]["dht11"]["status"] == "SENSOR_OFFLINE"

    repeated = client.post(
        "/api/v1/telemetry/ingest",
        headers={"X-Device-Key": "core-cutters-dev-device-key"},
        json=payload,
    )
    assert repeated.status_code == 201
    viewer_hdrs = login_as(client, "viewer", "Viewer@1234")
    offline_alerts = client.get(
        "/api/v1/alerts?severity=SENSOR_OFFLINE",
        headers=viewer_hdrs,
    ).json()
    assert len(offline_alerts) == 1
    assert "dht11" in offline_alerts[0]["message"]
