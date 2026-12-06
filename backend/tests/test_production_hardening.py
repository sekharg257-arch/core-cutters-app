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


def test_vercel_serverless_tmp_fallback_and_health_speed(client, monkeypatch):
    import time
    from app.config import is_serverless_readonly
    from app.routers import environment_router

    monkeypatch.setenv("VERCEL", "1")
    vercel_settings = Settings(_env_file=None)
    assert is_serverless_readonly() is True
    assert vercel_settings.resolved_database_url() == "sqlite:////tmp/core_cutters.db"
    assert environment_router._active_cache_write_path().as_posix() == "/tmp/surface_weather_cache.json"

    t0 = time.perf_counter()
    res = client.get("/health")
    elapsed_ms = (time.perf_counter() - t0) * 1000.0
    assert res.status_code == 200
    assert res.json()["status"] == "ok"
    assert elapsed_ms < 200.0


def test_security_headers_cors_trusted_host_and_sanitization(client):
    from app.main import app as root_app
    from app.schemas import SiteCreateRequest

    assert root_app.debug is False

    res = client.get("/health", headers={"X-Forwarded-Proto": "https"})
    assert res.status_code == 200
    assert res.headers.get("x-content-type-options") == "nosniff"
    assert res.headers.get("x-frame-options") == "DENY"
    assert res.headers.get("referrer-policy") == "strict-origin-when-cross-origin"
    assert "geolocation=()" in (res.headers.get("permissions-policy") or "")
    assert "max-age=31536000" in (res.headers.get("strict-transport-security") or "")

    # CORS allows configured Vercel default origin (when .env is absent) and denies third-party origins
    vercel_app = create_app(Settings(_env_file=None))
    vercel_client = TestClient(vercel_app)
    allowed_cors = vercel_client.options(
        "/api/v1/health",
        headers={
            "Origin": "https://core-cutters-app.vercel.app",
            "Access-Control-Request-Method": "GET",
        },
    )
    assert allowed_cors.status_code == 200
    assert allowed_cors.headers.get("access-control-allow-origin") == "https://core-cutters-app.vercel.app"

    blocked_cors = vercel_client.options(
        "/api/v1/health",
        headers={
            "Origin": "https://untrusted-attacker.example",
            "Access-Control-Request-Method": "GET",
        },
    )
    assert blocked_cors.headers.get("access-control-allow-origin") is None

    # TrustedHostMiddleware rejects forged Host header
    bad_host = client.get("/health", headers={"Host": "evil.example.com"})
    assert bad_host.status_code == 400

    # Input sanitization strips control chars
    site = SiteCreateRequest(
        name="  North\x00 Tunnel\x07  ",
        location="Panel\x1b B",
        description="Safe\x00 note",
    )
    assert site.name == "North Tunnel"
    assert site.location == "Panel B"
    assert site.description == "Safe note"


def test_ml_demo_predictor_and_json_webhook_env_fallback(monkeypatch):
    import asyncio
    from pathlib import Path
    import sys
    import httpx
    from app.config import get_settings
    from app.notifier import dispatch_webhook

    repo_root = Path(__file__).resolve().parents[2]
    if str(repo_root) not in sys.path:
        sys.path.insert(0, str(repo_root))
    import ml_demo_app

    safe_res = ml_demo_app.predict_subsidence_risk(
        mq4_adc=530,
        mq135_adc=490,
        mq2_adc=450,
        piezo_adc=190,
        hx711_raw=12200,
        distance_cm=208,
        trend_intensity=0.0,
    )
    assert safe_res["risk_level"] in ("SAFE", "WARNING", "CRITICAL")
    assert "precursor_dynamics" in safe_res

    crit_res = ml_demo_app.predict_subsidence_risk(
        mq4_adc=2950,
        mq135_adc=2480,
        mq2_adc=2320,
        piezo_adc=2650,
        hx711_raw=54000,
        distance_cm=138,
        accel_mag=2.1,
        gyro_mag=1.45,
        sw520d_tilt=1,
        trend_intensity=1.0,
    )
    assert crit_res["risk_level"] == "CRITICAL"

    captured: list[dict] = []

    class _FakeAsyncClient:
        def __init__(self, *args, **kwargs):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *args):
            return False

        async def post(self, url, **kwargs):
            captured.append({"url": url, "json": kwargs.get("json")})
            return httpx.Response(200, json={"ok": True})

    monkeypatch.setenv("ALERT_WEBHOOK_URL", "https://hooks.n8n.example/mine-alert")
    monkeypatch.setenv("ALERT_WEBHOOK_FORMAT", "json")
    get_settings.cache_clear()
    monkeypatch.setattr(httpx, "AsyncClient", _FakeAsyncClient)
    try:
        ok, detail = asyncio.run(
            dispatch_webhook(
                {"enabled": False, "url": ""},
                title="Gas Alert",
                message="CH4 rising",
                severity="CRITICAL",
                node_id="node_1",
                is_simulated=False,
            )
        )
        assert ok is True and "HTTP 200" in detail
        assert captured[0]["url"] == "https://hooks.n8n.example/mine-alert"
        assert captured[0]["json"]["severity"] == "CRITICAL"
    finally:
        get_settings.cache_clear()


def test_n8n_outbound_webhook_secret_sos_and_timeout_resilience(client, monkeypatch):
    import json
    from pathlib import Path
    import httpx
    import yaml
    from app.config import get_settings

    # Verify docker-compose.yml contains optional self-hosted n8n service and workflow JSON parses cleanly
    repo_root = Path(__file__).resolve().parents[2]
    compose = yaml.safe_load((repo_root / "docker-compose.yml").read_text(encoding="utf-8"))
    assert "n8n" in compose["services"]
    assert compose["services"]["n8n"]["image"] == "docker.n8n.io/n8nio/n8n:latest"
    workflow = json.loads(
        (repo_root / "n8n" / "core-cutters-emergency-workflow.json").read_text(encoding="utf-8")
    )
    assert len(workflow["nodes"]) >= 4

    captured: list[dict] = []

    class _RecordingClient:
        def __init__(self, *args, **kwargs):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *args):
            return False

        async def post(self, url, **kwargs):
            captured.append({"url": url, "headers": kwargs.get("headers") or {}, "json": kwargs.get("json") or {}})
            return httpx.Response(200, json={"accepted": True})

    monkeypatch.setenv("ALERT_WEBHOOK_URL", "http://n8n:5678/webhook/core-cutters-alert")
    monkeypatch.setenv("ALERT_WEBHOOK_SECRET", "n8n-shared-secret-token")
    monkeypatch.setenv("ALERT_WEBHOOK_FORMAT", "json")
    get_settings.cache_clear()
    monkeypatch.setattr(httpx, "AsyncClient", _RecordingClient)
    try:
        ing = client.post(
            "/api/v1/telemetry/ingest",
            headers={"X-Device-Key": "core-cutters-dev-device-key"},
            json={
                "node_id": "node_1",
                "is_simulated": False,
                "timestamp": datetime.now(timezone.utc).isoformat(),
                "readings": {
                    "worker_id": "MINER-07",
                    "mq4_adc": 3100,
                    "sos_pressed": True,
                    "temp_c": 36.0,
                    "humidity_pct": 80.0,
                },
            },
        )
        assert ing.status_code == 201
        assert len(captured) >= 1
        req = captured[0]
        assert req["url"] == "http://n8n:5678/webhook/core-cutters-alert"
        assert req["headers"].get("X-Webhook-Secret") == "n8n-shared-secret-token"
        body = req["json"]
        for key in (
            "event_type",
            "severity",
            "node_id",
            "worker_id",
            "risk_score",
            "precursor_dynamics",
            "hri_worker_assessment",
            "recommended_action",
            "timestamp",
        ):
            assert key in body
        assert body["event_type"] == "SOS_EMERGENCY"
        assert body["worker_id"] == "MINER-07"

        # Graceful timeout resilience when n8n is unreachable: ingest still returns 201
        class _TimeoutClient:
            def __init__(self, *args, **kwargs):
                pass

            async def __aenter__(self):
                return self

            async def __aexit__(self, *args):
                return False

            async def post(self, url, **kwargs):
                raise httpx.ReadTimeout("n8n unreachable")

        monkeypatch.setattr(httpx, "AsyncClient", _TimeoutClient)
        ing_timeout = client.post(
            "/api/v1/telemetry/ingest",
            headers={"X-Device-Key": "core-cutters-dev-device-key"},
            json={
                "node_id": "node_1",
                "is_simulated": False,
                "timestamp": datetime.now(timezone.utc).isoformat(),
                "readings": {"mq4_adc": 3150, "fall_detected": True},
            },
        )
        assert ing_timeout.status_code == 201
    finally:
        get_settings.cache_clear()
