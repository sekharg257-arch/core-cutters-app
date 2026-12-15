"""Phase 5 tests: /health DB check, ADMIN_INITIAL_PASSWORD, RPi5 gateway X-Device-Key & CI hygiene."""

import importlib.util
import json
from pathlib import Path
import sys

import httpx
import yaml

from app.config import Settings
from app.models import User
from app.pipeline import seed_database
from app.security import verify_password
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker


APP_ROOT = Path(__file__).resolve().parents[2]


def _load_module(name: str, file_path: Path):
    spec = importlib.util.spec_from_file_location(name, file_path)
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


def test_root_health_returns_db_status(client):
    resp = client.get("/health")
    assert resp.status_code == 200
    body = resp.json()
    assert body["status"] == "ok"
    assert body["database"] == "connected"


def test_admin_initial_password_env_used_in_production(tmp_path, monkeypatch):
    monkeypatch.setenv("ADMIN_INITIAL_PASSWORD", "Prod-Initial-Pass-2026!")
    settings = Settings(
        _env_file=None,
        environment="production",
        jwt_secret_key="j" * 32,
        device_api_key="d" * 32,
        sim_enabled_on_start=False,
    )
    settings.validate_runtime_configuration()
    assert settings.bootstrap_admin_credentials() == ("admin", "Prod-Initial-Pass-2026!")

    engine = create_engine(
        f"sqlite:///{tmp_path / 'prod_init.db'}",
        connect_args={"check_same_thread": False},
        future=True,
    )
    from app.database import Base

    Base.metadata.create_all(bind=engine)
    session_factory = sessionmaker(bind=engine, autoflush=False, future=True)
    db = session_factory()
    try:
        seed_database(
            db,
            seed_sim_baseline=False,
            seed_demo_users=False,
            bootstrap_admin=settings.bootstrap_admin_credentials(),
        )
        admin_user = db.query(User).filter(User.username == "admin").first()
        assert admin_user is not None and admin_user.is_active is True
        assert verify_password("Prod-Initial-Pass-2026!", admin_user.hashed_password)
        assert not verify_password("Admin@1234", admin_user.hashed_password)
    finally:
        db.close()
        Base.metadata.drop_all(bind=engine)
        engine.dispose()


def test_rpi5_serial_bridge_uses_x_device_key_and_retains_401_403(tmp_path):
    bridge = _load_module("rpi5_serial_bridge", APP_ROOT / "gateway" / "rpi5_serial_bridge.py")
    con = bridge._init_buffer_db(str(tmp_path / "buf.db"))

    attempts = {"count": 0, "headers": []}

    def handler(request: httpx.Request) -> httpx.Response:
        attempts["count"] += 1
        attempts["headers"].append(dict(request.headers))
        if attempts["count"] == 1:
            return httpx.Response(401, json={"detail": "Invalid key"})
        if attempts["count"] == 2:
            return httpx.Response(403, json={"detail": "Wrong site"})
        return httpx.Response(201, json={"status": "ok"})

    transport = httpx.MockTransport(handler)
    pkt = {"node_id": "node_1", "packet_seq": 1, "readings": {"mq4_adc": 610}}

    with httpx.Client(transport=transport) as http_client:
        # 401 retains packet in SQLite buffer and sends X-Device-Key
        status1 = bridge.send_or_buffer_packet(
            con, http_client, "https://example.invalid/api/v1/telemetry/ingest", "cc_dev_testkey", pkt
        )
        assert status1 == 401
        assert attempts["headers"][0]["x-device-key"] == "cc_dev_testkey"
        assert con.execute("SELECT COUNT(*) FROM pending_packets").fetchone()[0] == 1

        # 403 during drain keeps packet in SQLite buffer
        bridge._drain_buffer(
            con, http_client, "https://example.invalid/api/v1/telemetry/ingest", "cc_dev_testkey"
        )
        assert con.execute("SELECT COUNT(*) FROM pending_packets").fetchone()[0] == 1

        # 201 on next drain clears packet from SQLite buffer
        bridge._drain_buffer(
            con, http_client, "https://example.invalid/api/v1/telemetry/ingest", "cc_dev_testkey"
        )
        assert con.execute("SELECT COUNT(*) FROM pending_packets").fetchone()[0] == 0
    con.close()


def test_gateway_service_loads_core_cutters_env_and_handles_401_403(tmp_path, monkeypatch):
    gw = _load_module("gateway_service", APP_ROOT / "RASPBERRY_PI_GATEWAY" / "gateway_service.py")
    monkeypatch.setenv("ORGANISATION_ID", "1")
    monkeypatch.setenv("SITE_ID", "1")
    monkeypatch.setenv("GATEWAY_ID", "gw-pi5")
    monkeypatch.setenv("MQTT_HOST", "localhost")
    monkeypatch.setenv("MQTT_USERNAME", "node")
    monkeypatch.setenv("MQTT_PASSWORD", "secret")
    monkeypatch.setenv("MQTT_CA_FILE", "ca.pem")
    monkeypatch.setenv("CORE_CUTTERS_API_URL", "https://core-cutters-monitor.onrender.com/")
    monkeypatch.setenv("CORE_CUTTERS_DEVICE_KEY", "cc_dev_scoped_gateway_key")

    cfg = gw.GatewayConfig.from_env()
    assert cfg.cloud_url == "https://core-cutters-monitor.onrender.com"
    assert cfg.device_key == "cc_dev_scoped_gateway_key"

    outbox = gw.SQLiteOutbox(str(tmp_path / "outbox.sqlite3"))
    outbox.enqueue(
        {
            "message_id": "msg-00000001",
            "node_id": "node_1",
            "packet_seq": 1,
            "timestamp": "2026-12-03T10:00:00+00:00",
            "firmware_version": "1.0.0",
            "readings": {"mq4_adc": 600},
        }
    )
    assert gw.sync_once(outbox, lambda _batch: (401, {})) == 0
    assert outbox.count() == 1
    assert gw.sync_once(outbox, lambda _batch: (403, {})) == 0
    assert outbox.count() == 1
    assert gw.sync_once(outbox, lambda _batch: (200, {"accepted": 1, "duplicates": 0})) == 1
    assert outbox.count() == 0
    outbox.close()


def test_gitignore_ci_and_render_health_config():
    gitignore = (APP_ROOT / ".gitignore").read_text(encoding="utf-8")
    for pattern in (".env", ".venv/", "node_modules/", "frontend/dist/", "*.db", "*.sqlite*", "__pycache__/"):
        assert pattern in gitignore

    ci_cfg = yaml.safe_load((APP_ROOT / ".github" / "workflows" / "ci.yml").read_text(encoding="utf-8"))
    assert "backend-tests" in ci_cfg["jobs"]
    assert "frontend-build" in ci_cfg["jobs"]

    render_cfg = yaml.safe_load((APP_ROOT / "render.yaml").read_text(encoding="utf-8"))
    svc = render_cfg["services"][0]
    assert svc["healthCheckPath"] == "/health"
    env_keys = {e["key"] for e in svc["envVars"]}
    assert "ADMIN_INITIAL_PASSWORD" in env_keys


def test_hardware_strapping_pins_regulator_beacon_and_cmr2017_audit():
    ino1 = (APP_ROOT / "firmware" / "node1_esp32" / "node1_esp32.ino").read_text(encoding="utf-8")
    pin1 = (APP_ROOT / "ESP32_NODE1_FIRMWARE" / "include" / "pin_map.h").read_text(encoding="utf-8")
    assert "PIN_TRIG        = 27" in ino1
    assert "PIN_ECHO        = 13" in ino1
    assert "#define PIN_ULTRASONIC_TRIG 27" in pin1
    assert "#define PIN_ULTRASONIC_ECHO 13" in pin1
    assert "millis() % 1000" not in ino1

    pcb = (APP_ROOT / "EASYEDA_PCB_AND_FIELD_GUIDE.md").read_text(encoding="utf-8")
    assert "TPS63020" in pcb
    assert "+ `AMS1117-3.3V`" not in pcb

    bridge = _load_module("rpi5_serial_bridge_beacon", APP_ROOT / "gateway" / "rpi5_serial_bridge.py")
    beacon = json.loads(bridge.build_tdma_sync_beacon(7))
    assert beacon["type"] == "SYNC_BEACON"
    assert beacon["slots"]["node_1"] == [0, 450]
    assert beacon["slots"]["node_2"] == [500, 950]

    sops = json.loads((APP_ROOT / "backend" / "app" / "data" / "mining_sops.json").read_text(encoding="utf-8"))
    ids = {s["id"]: s for s in sops}
    assert "CMR-2017-R153" in ids
    assert "CMR-2017-R166" in ids
    assert "CMR-2017-R138" in ids
    assert "19.0%" in ids["CMR-2017-R153"]["content"]


def test_smart_helmet_firmware_pins_hri_commands_and_serial_bridge_outbox(tmp_path):
    helmet_pin = (APP_ROOT / "ESP32_HELMET_FIRMWARE" / "include" / "pin_map.h").read_text(encoding="utf-8")
    helmet_cpp = (APP_ROOT / "ESP32_HELMET_FIRMWARE" / "src" / "main.cpp").read_text(encoding="utf-8")
    helmet_ino = (APP_ROOT / "firmware" / "helmet_esp32s3" / "helmet_esp32s3.ino").read_text(encoding="utf-8")

    for src in (helmet_pin, helmet_ino):
        assert "TPS63020" in src
    assert "#define PIN_HELMET_I2C_SDA 8" in helmet_pin
    assert "#define PIN_HELMET_I2C_SCL 9" in helmet_pin
    assert "#define PIN_HELMET_SOS_BTN   0" in helmet_pin

    for cmd in ("EVACUATE_BUZZER", "LED_STROBE_WARN", "ACK_SOS_RESCUE_DISPATCHED", "SAFE_ALL_CLEAR"):
        assert cmd in helmet_cpp
        assert cmd in helmet_ino
    assert "SYNC_BEACON" in helmet_cpp
    assert "SYNC_BEACON" in helmet_ino

    bridge = _load_module("rpi5_serial_bridge_outbox", APP_ROOT / "gateway" / "rpi5_serial_bridge.py")
    con = bridge._init_buffer_db(str(tmp_path / "serial_bridge.db"))
    bridge._enqueue(con, {"node_id": "helmet_1", "node_type": "wearable", "readings": {"sos_pressed": True}})
    count_before = con.execute("SELECT COUNT(*) FROM pending_packets").fetchone()[0]
    assert count_before == 1

    class FakeResp:
        def __init__(self, code):
            self.status_code = code
            self.text = "err"

    class FakeClient:
        def __init__(self, code):
            self.code = code

        def post(self, *_args, **_kwargs):
            return FakeResp(self.code)

    bridge._drain_buffer(con, FakeClient(401), "http://invalid/ingest", "bad_key")
    assert con.execute("SELECT COUNT(*) FROM pending_packets").fetchone()[0] == 1
    bridge._drain_buffer(con, FakeClient(200), "http://invalid/ingest", "good_key")
    assert con.execute("SELECT COUNT(*) FROM pending_packets").fetchone()[0] == 0
    con.close()

