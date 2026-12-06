"""Phase 1 tests: WS ticket auth, scoped DeviceApiKey ingestion, and environment defaults."""

from datetime import datetime, timedelta, timezone

import pytest
from starlette.websockets import WebSocketDisconnect

from app.config import Settings
from app.models import Site, WsTicket
from app.security import hash_reset_token
from tests.conftest import login_as


def test_ws_ticket_single_use_expiry_and_rejects_jwt_query(client):
    assert client.post("/api/auth/ws-ticket").status_code == 401

    admin_hdrs = login_as(client, "admin", "Admin@1234")
    admin_jwt = admin_hdrs["Authorization"].split(" ", 1)[1]

    # Legacy ?token=<jwt> is rejected
    with pytest.raises(WebSocketDisconnect) as exc_info:
        with client.websocket_connect(f"/ws/telemetry?token={admin_jwt}"):
            pass
    assert exc_info.value.code == 4401

    # Request short-lived single-use ticket
    t_resp = client.post("/api/auth/ws-ticket", headers=admin_hdrs)
    assert t_resp.status_code == 200, t_resp.text
    ticket = t_resp.json()["ticket"]
    assert t_resp.json()["expires_in_seconds"] == 30

    # First connection succeeds and handles heartbeat ping/pong
    with client.websocket_connect(f"/ws/telemetry?ticket={ticket}") as ws:
        ws.send_text("ping")
        assert ws.receive_text() == "pong"

    # Reusing the same ticket is rejected (single-use)
    with pytest.raises(WebSocketDisconnect) as reuse_exc:
        with client.websocket_connect(f"/ws/telemetry?ticket={ticket}"):
            pass
    assert reuse_exc.value.code == 4401


def test_ws_ticket_rejects_expired_ticket(client):
    admin_hdrs = login_as(client, "admin", "Admin@1234")
    ticket = client.post("/api/auth/ws-ticket", headers=admin_hdrs).json()["ticket"]

    # Force ticket expiration via the test session override
    from app.main import app
    from app.database import get_db

    db_gen = app.dependency_overrides[get_db]()
    db = next(db_gen)
    try:
        row = db.query(WsTicket).filter(WsTicket.ticket_hash == hash_reset_token(ticket)).first()
        assert row is not None
        row.expires_at = datetime.now(timezone.utc) - timedelta(seconds=5)
        db.commit()
    finally:
        db_gen.close()

    with pytest.raises(WebSocketDisconnect) as exp_exc:
        with client.websocket_connect(f"/ws/telemetry?ticket={ticket}"):
            pass
    assert exp_exc.value.code == 4401


def test_device_api_key_crud_scoping_and_human_jwt_rejection(client):
    admin_hdrs = login_as(client, "admin", "Admin@1234")
    operator_hdrs = login_as(client, "operator", "Operator@1234")
    viewer_hdrs = login_as(client, "viewer", "Viewer@1234")

    # Human JWT must NOT authenticate hardware ingestion
    jwt_ingest = client.post(
        "/api/v1/telemetry/ingest",
        headers=admin_hdrs,
        json={"node_id": "node_1", "readings": {"mq4_adc": 610}},
    )
    assert jwt_ingest.status_code == 401

    # Only Admin can create device API keys
    assert (
        client.post(
            "/api/v1/devices/api-keys",
            headers=operator_hdrs,
            json={"name": "Pi5 Gateway", "site_id": 1},
        ).status_code
        == 403
    )
    assert (
        client.post(
            "/api/v1/devices/api-keys",
            headers=viewer_hdrs,
            json={"name": "Pi5 Gateway", "site_id": 1},
        ).status_code
        == 403
    )

    created = client.post(
        "/api/v1/devices/api-keys",
        headers=admin_hdrs,
        json={"name": "RPi5 Mine Alpha", "site_id": 1},
    )
    assert created.status_code == 201, created.text
    key_data = created.json()
    raw_key = key_data["api_key"]
    key_id = key_data["id"]
    assert raw_key.startswith("cc_dev_")

    # Listed keys never leak raw secret
    listed = client.get("/api/v1/devices/api-keys", headers=admin_hdrs)
    assert listed.status_code == 200
    assert len(listed.json()) == 1
    assert "api_key" not in listed.json()[0]

    # Scoped device key ingests node_1 in site 1
    ing = client.post(
        "/api/v1/telemetry/ingest",
        headers={"X-Device-Key": raw_key},
        json={"node_id": "node_1", "is_simulated": False, "readings": {"mq4_adc": 640}},
    )
    assert ing.status_code == 201, ing.text
    assert ing.json()["org_id"] == 1

    # Another org's node is forbidden with org1's scoped key
    reg2 = client.post(
        "/api/v1/auth/register",
        json={
            "full_name": "Org2 Owner",
            "email": "owner2@mine.com",
            "organization_name": "Mine Two",
            "password": "StrongPassword2",
        },
    ).json()
    org2_hdrs = {"Authorization": f"Bearer {reg2['access_token']}"}
    site2 = client.post(
        "/api/v1/sites",
        headers=org2_hdrs,
        json={"name": "Shaft 2", "location": "West", "description": "Org2"},
    ).json()
    client.post(
        "/api/v1/nodes",
        headers=org2_hdrs,
        json={
            "node_id": "org2_node",
            "site_id": site2["id"],
            "name": "Org2 Node",
            "location_label": "West",
            "profile": "environmental_gas",
        },
    )
    cross_org = client.post(
        "/api/v1/telemetry/ingest",
        headers={"X-Device-Key": raw_key},
        json={"node_id": "org2_node", "is_simulated": False, "readings": {"mq2_adc": 500}},
    )
    assert cross_org.status_code == 403

    # Revoking key immediately blocks ingestion
    rev = client.delete(f"/api/v1/devices/api-keys/{key_id}", headers=admin_hdrs)
    assert rev.status_code == 204
    after_revoke = client.post(
        "/api/v1/telemetry/ingest",
        headers={"X-Device-Key": raw_key},
        json={"node_id": "node_1", "is_simulated": False, "readings": {"mq4_adc": 650}},
    )
    assert after_revoke.status_code == 401


def test_env_sim_enabled_defaults(monkeypatch):
    monkeypatch.delenv("SIM_ENABLED_ON_START", raising=False)
    prod_settings = Settings(_env_file=None, ENV="production", jwt_secret_key="j" * 32, device_api_key="d" * 32)
    assert prod_settings.environment == "production"
    assert prod_settings.sim_enabled_on_start is False

    dev_settings = Settings(_env_file=None, ENV="development")
    assert dev_settings.environment == "development"
    assert dev_settings.sim_enabled_on_start is False
