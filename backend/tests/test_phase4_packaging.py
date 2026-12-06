"""Phase 4 tests: WS org_id isolation, cross-org calibration isolation, and packaging manifests."""

from pathlib import Path

import yaml

from tests.conftest import login_as


APP_ROOT = Path(__file__).resolve().parents[2]


def test_ws_broadcast_and_calibration_tenant_isolation(client):
    org1_hdrs = login_as(client, "admin", "Admin@1234")

    # Register Org 2
    reg2 = client.post(
        "/api/v1/auth/register",
        json={
            "full_name": "Tenant Two Admin",
            "email": "ws_org2@mine.com",
            "organization_name": "Org2 Mining",
            "password": "StrongOrg2Password!",
        },
    ).json()
    org2_hdrs = {"Authorization": f"Bearer {reg2['access_token']}"}

    # Org 2 cannot calibrate Org 1's node_1
    assert (
        client.post(
            "/api/v1/devices/nodes/node_1/calibrate",
            headers=org2_hdrs,
            json={"auto_zero_from_latest": True},
        ).status_code
        == 404
    )

    # Connect Org 1 and Org 2 WS sockets via single-use tickets
    t1 = client.post("/api/auth/ws-ticket", headers=org1_hdrs).json()["ticket"]
    t2 = client.post("/api/auth/ws-ticket", headers=org2_hdrs).json()["ticket"]

    with client.websocket_connect(f"/ws/telemetry?ticket={t1}") as ws1:
        with client.websocket_connect(f"/ws/telemetry?ticket={t2}") as ws2:
            # Ingest telemetry for Org 1 node_1
            ing = client.post(
                "/api/v1/telemetry/ingest",
                headers={"X-Device-Key": "core-cutters-dev-device-key"},
                json={"node_id": "node_1", "is_simulated": False, "readings": {"mq4_adc": 615}},
            )
            assert ing.status_code == 201

            # Org 1 receives broadcast; Org 2 does NOT receive Org 1's data
            msg1 = ws1.receive_json()
            assert msg1["type"] == "telemetry"
            assert msg1["data"]["org_id"] == 1
            ws2.send_text("ping")
            assert ws2.receive_text() == "pong"


def test_production_packaging_files_and_dev_script():
    dockerfile = (APP_ROOT / "Dockerfile").read_text(encoding="utf-8")
    assert "AS frontend-build" in dockerfile
    assert "gunicorn -k uvicorn.workers.UvicornWorker app.main:app" in dockerfile
    assert "${PORT:-8000}" in dockerfile

    render_cfg = yaml.safe_load((APP_ROOT / "render.yaml").read_text(encoding="utf-8"))
    assert len(render_cfg["databases"]) == 1
    assert render_cfg["databases"][0]["name"] == "core-cutters-db"
    svc = render_cfg["services"][0]
    assert svc["runtime"] == "docker"
    assert svc["healthCheckPath"] == "/health"
    env_map = {item["key"]: item for item in svc["envVars"]}
    assert env_map["DATABASE_URL"]["fromDatabase"]["name"] == "core-cutters-db"
    assert env_map["SIM_ENABLED_ON_START"]["value"] == "false"
    assert env_map["ENVIRONMENT"]["value"] == "production"
    assert env_map["JWT_SECRET"]["generateValue"] is True
    assert env_map["MINE_LATITUDE"]["value"] == "23.7957"
    assert env_map["MINE_LONGITUDE"]["value"] == "86.4304"
    for secret_key in (
        "ADMIN_INITIAL_PASSWORD",
        "GMAIL_SENDER",
        "GMAIL_APP_PASSWORD",
        "ADMIN_ALERT_GMAIL",
        "TELEGRAM_BOT_TOKEN",
        "TELEGRAM_CHAT_ID",
    ):
        assert env_map[secret_key]["sync"] is False

    dockerignore = (APP_ROOT / ".dockerignore").read_text(encoding="utf-8")
    assert "backend/app/data/data*" in dockerignore
    assert "artifacts" not in dockerignore

    dev_ps1 = (APP_ROOT / "start-dev.ps1").read_text(encoding="utf-8")
    assert "-m uvicorn app.main:app --reload" in dev_ps1


def test_single_port_spa_fallback_does_not_intercept_api_or_health(client):
    assert client.get("/health").status_code == 200
    assert client.get("/api/v1/health").status_code == 200
    # Non-existent /api/* must return JSON 404, never SPA index.html
    missing_api = client.get("/api/v1/nonexistent-route")
    assert missing_api.status_code == 404
    assert "detail" in missing_api.json()
    # When frontend/dist is built, client-side routes fall back cleanly to index.html
    if (APP_ROOT / "frontend" / "dist" / "index.html").is_file():
        spa = client.get("/overview")
        assert spa.status_code == 200
        assert "text/html" in spa.headers.get("content-type", "")
