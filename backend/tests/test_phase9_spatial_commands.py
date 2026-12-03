"""Phase 9 tests: Spatial correlation + Dijkstra evacuation, cross-sensor physics/drift, and downlink commands."""

from datetime import datetime, timedelta, timezone
from pathlib import Path
import sys

from app.sensor_health import evaluate_sensor_health
from app.spatial_engine import compute_evacuation_route
from tests.conftest import login_as

GATEWAY_DIR = Path(__file__).resolve().parents[2] / "RASPBERRY_PI_GATEWAY"
if str(GATEWAY_DIR) not in sys.path:
    sys.path.insert(0, str(GATEWAY_DIR))

from gateway_service import poll_and_ack_commands  # noqa: E402


def test_spatial_correlation_and_dijkstra_evacuation_route(client):
    viewer_hdrs = login_as(client, "viewer", "Viewer@1234")
    base_ts = datetime.now(timezone.utc) - timedelta(minutes=2)

    # Warmup node_1 and node_2 baselines (need >= 12 samples for ML baseline window)
    for i in range(12):
        t = (base_ts + timedelta(seconds=i * 5)).isoformat()
        r1 = client.post(
            "/api/v1/telemetry/ingest",
            headers={"X-Device-Key": "core-cutters-dev-device-key"},
            json={
                "node_id": "node_1",
                "is_simulated": False,
                "timestamp": t,
                "readings": {
                    "mq4_adc": 600,
                    "mq135_adc": 520,
                    "mq2_adc": 550,
                    "temp_c": 27.5,
                    "humidity_pct": 62.0,
                    "tilt_detected": False,
                    "accel_x": 0.01,
                    "accel_y": -0.01,
                    "accel_z": 1.0,
                    "gyro_x": 0.1,
                    "gyro_y": 0.0,
                    "gyro_z": 0.0,
                    "piezo_adc": 120,
                    "hx711_raw": 124000,
                    "distance_cm": 185.0,
                },
            },
        )
        assert r1.status_code == 201
        r2 = client.post(
            "/api/v1/telemetry/ingest",
            headers={"X-Device-Key": "core-cutters-dev-device-key"},
            json={
                "node_id": "node_2",
                "is_simulated": False,
                "timestamp": t,
                "readings": {"mq2_adc": 540, "temp_c": None, "humidity_pct": None},
            },
        )
        assert r2.status_code == 201

    # Inject correlated hazard on both node_2 and node_1 within 15s
    hazard_ts = datetime.now(timezone.utc)
    h2 = client.post(
        "/api/v1/telemetry/ingest",
        headers={"X-Device-Key": "core-cutters-dev-device-key"},
        json={
            "node_id": "node_2",
            "is_simulated": False,
            "timestamp": hazard_ts.isoformat(),
            "readings": {"mq2_adc": 3600, "temp_c": None, "humidity_pct": None},
        },
    )
    assert h2.status_code == 201

    h1 = client.post(
        "/api/v1/telemetry/ingest",
        headers={"X-Device-Key": "core-cutters-dev-device-key"},
        json={
            "node_id": "node_1",
            "is_simulated": False,
            "timestamp": (hazard_ts + timedelta(seconds=10)).isoformat(),
            "readings": {
                "mq4_adc": 3500,
                "mq135_adc": 2200,
                "mq2_adc": 2900,
                "temp_c": 34.0,
                "humidity_pct": 70.0,
                "tilt_detected": True,
                "accel_x": 0.45,
                "accel_y": -0.3,
                "accel_z": 1.35,
                "gyro_x": 4.0,
                "gyro_y": -3.2,
                "gyro_z": 2.1,
                "piezo_adc": 1800,
                "hx711_raw": 195000,
                "distance_cm": 135.0,
            },
        },
    )
    assert h1.status_code == 201
    h1_body = h1.json()
    assert h1_body["explainability"]["cross_node"]["correlated"] is True
    assert h1_body["explainability"]["cross_node"]["event_type"] == "Mine-Wide Correlated Event"

    # Evacuation route should recognize node_2 as elevated hazard and route node_1 -> junction_a -> surface_portal
    route_res = client.get("/api/v1/sites/evacuation-route?start_node=node_1", headers=viewer_hdrs)
    assert route_res.status_code == 200
    route = route_res.json()
    assert route["path"] == ["node_1", "junction_a", "surface_portal"]
    assert "node_2" not in route["path"]
    assert "node_2" in (route["blocked_nodes"] + route["warning_nodes"])

    # Direct Dijkstra check: from node_2 when junction_a is CRITICAL vs vent_shaft SAFE -> goes via vent_shaft
    alt_route = compute_evacuation_route(
        "node_2",
        {"node_1": "CRITICAL", "junction_a": "CRITICAL", "node_2": "WARNING", "vent_shaft": "SAFE"},
    )
    assert alt_route["path"] == ["node_2", "vent_shaft", "surface_portal"]


def test_cross_sensor_piezo_disconnected_and_page_hinkley_drift():
    now = datetime.now(timezone.utc)
    # 1. Cross-sensor physics check: strong IMU shake + piezo_adc=0 => PIEZO_DISCONNECTED
    health_res = evaluate_sensor_health(
        node_id="node_1",
        readings={
            "mq4_adc": 620,
            "mq135_adc": 530,
            "mq2_adc": 560,
            "temp_c": 27.0,
            "humidity_pct": 60.0,
            "tilt_detected": False,
            "accel_x": 0.42,
            "accel_y": -0.35,
            "accel_z": 1.38,
            "gyro_x": 1.2,
            "gyro_y": -0.9,
            "gyro_z": 0.6,
            "piezo_adc": 0,
            "hx711_raw": 124500,
            "distance_cm": 185.0,
        },
        sensor_config={},
        timestamp=now,
        recent_readings=[],
        now=now,
    )
    assert health_res["sensors"]["piezo_adc"]["status"] == "PIEZO_DISCONNECTED"

    # 2. Slow gradual Page-Hinkley baseline creep on mq4_adc => RECALIBRATION_DUE
    recent_drift = [
        {"mq4_adc": 600 + i * 18, "mq135_adc": 520, "mq2_adc": 550, "piezo_adc": 120, "hx711_raw": 124500, "distance_cm": 185.0}
        for i in range(14)
    ]
    drift_res = evaluate_sensor_health(
        node_id="node_1",
        readings={
            "mq4_adc": 600 + 14 * 18,
            "mq135_adc": 520,
            "mq2_adc": 550,
            "temp_c": 27.0,
            "humidity_pct": 60.0,
            "tilt_detected": False,
            "accel_x": 0.01,
            "accel_y": 0.0,
            "accel_z": 1.0,
            "gyro_x": 0.0,
            "gyro_y": 0.0,
            "gyro_z": 0.0,
            "piezo_adc": 120,
            "hx711_raw": 124500,
            "distance_cm": 185.0,
        },
        sensor_config={},
        timestamp=now,
        recent_readings=recent_drift,
        now=now,
    )
    assert drift_res["sensors"]["mq4_adc"]["status"] == "RECALIBRATION_DUE"


def test_downlink_command_issue_poll_and_gateway_ack(client):
    op_hdrs = login_as(client, "operator", "Operator@1234")
    viewer_hdrs = login_as(client, "viewer", "Viewer@1234")

    # Viewer cannot issue actuation commands
    v_res = client.post(
        "/api/v1/devices/nodes/node_1/command",
        headers=viewer_hdrs,
        json={"command": "EXHAUST_FAN_ON"},
    )
    assert v_res.status_code == 403

    # Operator queues command
    issue_res = client.post(
        "/api/v1/devices/nodes/node_1/command",
        headers=op_hdrs,
        json={"command": "EXHAUST_FAN_ON", "params": {"duration_sec": 120}},
    )
    assert issue_res.status_code == 201
    cmd = issue_res.json()
    assert cmd["status"] == "PENDING"
    assert cmd["command"] == "EXHAUST_FAN_ON"

    # Reject pending poll without X-Device-Key
    no_key = client.get("/api/v1/devices/commands/pending")
    assert no_key.status_code == 401

    # Gateway polls and acks via poll_and_ack_commands helper
    class _ClientAdapter:
        def get(self, url, headers=None):
            path = url.split("http://testserver")[-1]
            return client.get(path, headers=headers)

        def post(self, url, headers=None, json=None):
            path = url.split("http://testserver")[-1]
            return client.post(path, headers=headers, json=json)

    executed = []
    acked = poll_and_ack_commands(
        _ClientAdapter(),
        "http://testserver",
        "core-cutters-dev-device-key",
        executor=executed.append,
    )
    assert len(executed) == 1
    assert executed[0]["command"] == "EXHAUST_FAN_ON"
    assert len(acked) == 1
    assert acked[0]["status"] == "ACKED"

    # Confirm pending queue is now empty
    remaining = client.get(
        "/api/v1/devices/commands/pending",
        headers={"X-Device-Key": "core-cutters-dev-device-key"},
    ).json()
    assert remaining == []
