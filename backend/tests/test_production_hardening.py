"""Production hardening acceptance tests: rate limiting, docs/CORS lockdown, and hardware integrity."""

from datetime import datetime, timedelta, timezone

from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app
from app.sensor_health import evaluate_sensor_health
from tests.conftest import login_as


def test_login_rate_limit_triggers_429(client):
    # First 10 failed login attempts from same client IP return 401; 11th returns 429
    for _ in range(10):
        res = client.post(
            "/api/v1/auth/login",
            json={"username": "nonexistent_user", "password": "wrong_password"},
        )
        assert res.status_code == 401

    blocked = client.post(
        "/api/v1/auth/login",
        json={"username": "nonexistent_user", "password": "wrong_password"},
    )
    assert blocked.status_code == 429
    assert "rate limit" in blocked.json()["detail"].lower()


def test_production_disables_docs_and_rejects_wildcard_cors(client):
    # Development app exposes /docs
    assert client.get("/docs").status_code == 200
    assert client.get("/openapi.json").status_code == 200

    # Production app disables /docs, /redoc, /openapi.json
    prod_settings = Settings(
        _env_file=None,
        environment="production",
        jwt_secret_key="x" * 40,
        device_api_key="y" * 40,
        cors_origins="https://app.corecutters.example",
        sim_enabled_on_start=False,
    )
    prod_settings.validate_runtime_configuration()
    prod_app = create_app(prod_settings)
    assert prod_app.docs_url is None
    assert prod_app.redoc_url is None
    assert prod_app.openapi_url is None
    prod_client = TestClient(prod_app)

    assert prod_client.get("/docs").status_code == 404
    assert prod_client.get("/redoc").status_code == 404
    assert prod_client.get("/openapi.json").status_code == 404

    # Wildcard '*' in ALLOWED_ORIGINS must fail production validation
    bad_cors_settings = Settings(
        _env_file=None,
        environment="production",
        jwt_secret_key="x" * 40,
        device_api_key="y" * 40,
        ALLOWED_ORIGINS="*",
        sim_enabled_on_start=False,
    )
    try:
        bad_cors_settings.validate_runtime_configuration()
        raise AssertionError("Expected wildcard CORS to be rejected in production")
    except RuntimeError as exc:
        assert "wildcard" in str(exc).lower()


def test_null_readings_never_coerced_to_zero_and_raw_adc_preserved(client):
    op_hdrs = login_as(client, "operator", "Operator@1234")
    viewer_hdrs = login_as(client, "viewer", "Viewer@1234")

    # Configure Node 2 DHT11 explicitly as SENSOR_OFFLINE (never fabricated)
    cfg_res = client.patch(
        "/api/v1/nodes/node_2",
        headers=op_hdrs,
        json={"sensors": {"mq2_adc": "ACTIVE", "dht11": "SENSOR_OFFLINE"}},
    )
    assert cfg_res.status_code == 200

    # Ingest Node 2 with null DHT11 fields — must stay NULL and SENSOR_OFFLINE, never 0
    n2_res = client.post(
        "/api/v1/telemetry/ingest",
        headers={"X-Device-Key": "core-cutters-dev-device-key"},
        json={
            "node_id": "node_2",
            "is_simulated": False,
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "readings": {"mq2_adc": 612, "temp_c": None, "humidity_pct": None},
        },
    )
    assert n2_res.status_code == 201
    n2_body = n2_res.json()
    assert n2_body["readings"]["temp_c"] is None
    assert n2_body["readings"]["humidity_pct"] is None
    assert n2_body["health"]["sensors"]["dht11"]["status"] == "SENSOR_OFFLINE"
    assert n2_body["raw_units"]["mq2_adc"] == "ADC"
    assert n2_body["server_received_at"] is not None

    # Active sensor with None must be flagged FAULT directly in sensor_health, never coerced to 0
    null_health = evaluate_sensor_health(
        node_id="node_1",
        readings={"mq4_adc": None, "mq135_adc": 500, "mq2_adc": 500},
        sensor_config={"mq4_adc": "ACTIVE", "mq135_adc": "ACTIVE", "mq2_adc": "ACTIVE"},
        timestamp=datetime.now(timezone.utc),
    )
    assert null_health["sensors"]["mq4_adc"]["status"] == "FAULT"

    # Calibrate node_1 and ensure raw_readings stay preserved alongside calibrated readings
    client.post(
        "/api/v1/devices/nodes/node_1/calibrate",
        headers=op_hdrs,
        json={"mq4_baseline_adc": 500},
    )
    n1_res = client.post(
        "/api/v1/telemetry/ingest",
        headers={"X-Device-Key": "core-cutters-dev-device-key"},
        json={
            "node_id": "node_1",
            "is_simulated": False,
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "readings": {
                "mq4_adc": 640,
                "mq135_adc": 520,
                "mq2_adc": 560,
                "temp_c": 27.5,
                "humidity_pct": 62.0,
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
        },
    )
    assert n1_res.status_code == 201
    n1_body = n1_res.json()
    assert n1_body["readings"]["mq4_adc"] == 140.0
    assert n1_body["explainability"]["raw_readings"]["mq4_adc"] == 640
    assert n1_body["explainability"]["raw_units"]["mq4_adc"] == "ADC"
    assert "server_received_at" in n1_body["explainability"]

    # Future timestamp (> 5m ahead) rejected cleanly with 422
    future_res = client.post(
        "/api/v1/telemetry/ingest",
        headers={"X-Device-Key": "core-cutters-dev-device-key"},
        json={
            "node_id": "node_2",
            "is_simulated": False,
            "timestamp": (datetime.now(timezone.utc) + timedelta(minutes=15)).isoformat(),
            "readings": {"mq2_adc": 600, "temp_c": None, "humidity_pct": None},
        },
    )
    assert future_res.status_code == 422
    assert client.get("/api/v1/telemetry/latest?mode=live", headers=viewer_hdrs).status_code == 200
