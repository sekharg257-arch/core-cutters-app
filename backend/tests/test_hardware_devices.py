from datetime import datetime, timezone

from tests.conftest import login_as


def _register_gateway(client, headers, gateway_id="gateway-a"):
    response = client.post(
        "/api/v1/devices/gateways",
        headers=headers,
        json={"gateway_id": gateway_id, "site_id": 1},
    )
    assert response.status_code == 201, response.text
    return response.json()["cloud_key"]


def _packet(message_id="message-0001", node_id="node_1"):
    return {
        "message_id": message_id,
        "node_id": node_id,
        "packet_seq": 1,
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "firmware_version": "test-fw",
        "readings": {"mq4_adc": 1200, "distance_cm": 80.5},
        "sensors": [
            {
                "sensor_id": "mq4",
                "raw_value": 1200,
                "calibrated_value": None,
                "unit": "adc",
                "health": "GOOD",
                "calibration_status": "NOT_CALIBRATED",
            }
        ],
    }


def test_gateway_batch_is_scoped_deduplicated_and_statused(client):
    user_headers = login_as(client, "admin", "Admin@1234")
    gateway_key = _register_gateway(client, user_headers)
    attached = client.post(
        "/api/v1/devices/nodes",
        headers=user_headers,
        json={"node_id": "node_1", "gateway_id": "gateway-a"},
    )
    assert attached.status_code == 201, attached.text

    heartbeat = client.post(
        "/api/v1/gateways/gateway-a/nodes/node_1/heartbeat",
        headers={"X-Gateway-Key": gateway_key},
        json={
            "status": "ONLINE",
            "firmware_version": "test-fw",
            "timestamp": datetime.now(timezone.utc).isoformat(),
        },
    )
    assert heartbeat.status_code == 200, heartbeat.text

    url = "/api/v1/gateways/gateway-a/telemetry/batch"
    headers = {"X-Gateway-Key": gateway_key}
    body = {"packets": [_packet()]}
    first = client.post(url, headers=headers, json=body)
    assert first.status_code == 200, first.text
    assert first.json()["accepted"] == 1
    assert first.json()["duplicates"] == 0
    record = first.json()["records"][0]
    assert record["gateway_id"] == "gateway-a"
    assert record["readings"]["mq4_adc"] == 1200
    assert record["health"]["sensors"]["mq4_adc"]["status"] == "NOT_CALIBRATED"
    assert record["readings"]["sensor_metadata"][0]["calibration_status"] == "NOT_CALIBRATED"

    replay = client.post(url, headers=headers, json=body)
    assert replay.status_code == 200, replay.text
    assert replay.json()["accepted"] == 0
    assert replay.json()["duplicates"] == 1
    assert len(client.get("/api/v1/telemetry/history?mode=live", headers=user_headers).json()) == 1

    status_response = client.get("/api/v1/devices/status", headers=user_headers)
    assert status_response.status_code == 200
    assert status_response.json()[0]["status"] == "ONLINE"


def test_gateway_batch_rejects_wrong_key_and_unattached_node(client):
    user_headers = login_as(client, "admin", "Admin@1234")
    gateway_key = _register_gateway(client, user_headers)
    gateway_b_key = _register_gateway(client, user_headers, gateway_id="gateway-b")
    client.post(
        "/api/v1/devices/nodes",
        headers=user_headers,
        json={"node_id": "node_1", "gateway_id": "gateway-a"},
    )

    url = "/api/v1/gateways/gateway-a/telemetry/batch"
    invalid_key = client.post(url, headers={"X-Gateway-Key": "not-the-key"}, json={"packets": [_packet()]})
    assert invalid_key.status_code == 401

    wrong_gateway = client.post(
        "/api/v1/gateways/gateway-b/telemetry/batch",
        headers={"X-Gateway-Key": gateway_b_key},
        json={"packets": [_packet(message_id="message-0002")]},
    )
    assert wrong_gateway.status_code == 403

    assert gateway_key


def test_gateway_rejects_naive_timestamps_and_nested_readings(client):
    user_headers = login_as(client, "admin", "Admin@1234")
    gateway_key = _register_gateway(client, user_headers)
    _ = client.post(
        "/api/v1/devices/nodes",
        headers=user_headers,
        json={"node_id": "node_1", "gateway_id": "gateway-a"},
    )
    packet = _packet(message_id="message-0003")
    packet["timestamp"] = "2026-12-03T10:00:00"
    packet["readings"] = {"mq4_adc": {"raw": 10}}
    response = client.post(
        "/api/v1/gateways/gateway-a/telemetry/batch",
        headers={"X-Gateway-Key": gateway_key},
        json={"packets": [packet]},
    )
    assert response.status_code == 422
