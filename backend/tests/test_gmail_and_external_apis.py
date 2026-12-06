"""Tests for Gmail SMTP/API fallback, OTP recovery, Google OAuth config, weather & telemetry export."""

import httpx
from app.routers import environment_router
from tests.conftest import login_as


def test_google_oauth_config_and_otp_recovery_flow(client):
    cfg_res = client.get("/api/v1/auth/google/config")
    assert cfg_res.status_code == 200
    cfg_body = cfg_res.json()
    assert "enabled" in cfg_body
    assert cfg_body["provider"] == "google_oauth2"

    # Request 6-digit OTP (development fallback when Gmail SMTP is unconfigured)
    req_res = client.post(
        "/api/v1/auth/recover/request-otp",
        json={"identifier": "viewer@corecutters.local"},
    )
    assert req_res.status_code == 200
    req_body = req_res.json()
    assert req_body["accepted"] is True
    otp = req_body.get("demo_otp")
    assert otp is not None and len(otp) == 6 and otp.isdigit()

    # Wrong OTP rejected cleanly
    bad_verify = client.post(
        "/api/v1/auth/recover/verify-otp",
        json={
            "identifier": "viewer@corecutters.local",
            "otp": "000000" if otp != "000000" else "111111",
            "new_password": "NewViewer@2026",
        },
    )
    assert bad_verify.status_code == 400

    # Valid OTP resets password & allows login, then restore original password for test isolation
    ok_verify = client.post(
        "/api/v1/auth/recover/verify-otp",
        json={
            "identifier": "viewer@corecutters.local",
            "otp": otp,
            "new_password": "NewViewer@2026",
        },
    )
    assert ok_verify.status_code == 200
    new_hdrs = login_as(client, "viewer@corecutters.local", "NewViewer@2026")
    restore = client.post(
        "/api/v1/auth/change-password",
        headers=new_hdrs,
        json={"current_password": "NewViewer@2026", "new_password": "Viewer@1234"},
    )
    assert restore.status_code == 200


def test_gmail_config_test_send_and_webhook_test_endpoint(client):
    op_hdrs = login_as(client, "operator", "Operator@1234")

    # Save org alert Gmail recipient
    save_res = client.put(
        "/api/v1/notifications/gmail-config",
        headers=op_hdrs,
        json={
            "enabled": True,
            "recipients": "safety.lead@gmail.com",
            "min_severity": "CRITICAL",
        },
    )
    assert save_res.status_code == 200
    assert save_res.json()["recipients"] == "safety.lead@gmail.com"

    # Trigger test Gmail (expects safe fallback instructions when SMTP .env keys are empty)
    gmail_test = client.post(
        "/api/v1/notifications/test-gmail",
        headers=op_hdrs,
        json={"kind": "hazard"},
    )
    assert gmail_test.status_code == 200
    gb = gmail_test.json()
    assert "delivered" in gb
    assert gb["mode"] in {"fallback_unconfigured", "gmail_smtp", "gmail_api_oauth2"}
    if not gb["delivered"]:
        assert "GMAIL_SENDER" in gb["setup_instructions"]

    # Shift summary variant
    shift_test = client.post(
        "/api/v1/notifications/test-gmail",
        headers=op_hdrs,
        json={"kind": "shift_summary"},
    )
    assert shift_test.status_code == 200

    # Direct webhook test (mocked outbound transport via clean failure URL -> handled gracefully)
    wh_res = client.post(
        "/api/v1/notifications/webhook-test",
        headers=op_hdrs,
        json={"format": "teams", "url": ""},
    )
    assert wh_res.status_code == 200
    assert wh_res.json()["format"] == "teams"


def test_surface_weather_fallback_and_telemetry_export_formats(client, monkeypatch):
    viewer_hdrs = login_as(client, "viewer", "Viewer@1234")

    async def _fail_weather(*args, **kwargs):
        raise httpx.ConnectError("offline simulation")

    monkeypatch.setattr(environment_router.httpx.AsyncClient, "get", _fail_weather)

    w_res = client.get("/api/v1/environment/surface-weather", headers=viewer_hdrs)
    assert w_res.status_code == 200
    wb = w_res.json()
    assert wb["live"] is False
    assert wb["source"] == "offline_cached_baseline"
    assert "surface_pressure_hpa" in wb
    assert wb["methane_outgassing_risk"] in {"LOW", "MODERATE", "ELEVATED"}

    # CSV & JSON telemetry audit exports
    csv_res = client.get("/api/v1/telemetry/export?format=csv", headers=viewer_hdrs)
    assert csv_res.status_code == 200
    assert "text/csv" in csv_res.headers["content-type"]
    assert "node_id" in csv_res.text

    json_res = client.get("/api/v1/telemetry/export?format=json", headers=viewer_hdrs)
    assert json_res.status_code == 200
    assert "application/json" in json_res.headers["content-type"]
    jb = json_res.json()
    assert "records" in jb and isinstance(jb["records"], list)


def test_gmail_inbox_send_sync_squirt_and_security_audit(client, monkeypatch):
    admin_hdrs = login_as(client, "admin", "Admin@1234")
    op_hdrs = login_as(client, "operator", "Operator@1234")

    # 1. Unconfigured Gmail inbox returns explicit configured=False with zero fake messages
    inbox_res = client.get("/api/v1/gmail/inbox?limit=10&q=ACK", headers=op_hdrs)
    assert inbox_res.status_code == 200
    ib = inbox_res.json()
    assert ib["configured"] is False
    assert ib["mode"] == "unconfigured"
    assert ib["count"] == 0
    assert ib["messages"] == []
    for key_name in (
        "GMAIL_SENDER",
        "GMAIL_APP_PASSWORD",
        "ADMIN_ALERT_GMAIL",
        "TELEGRAM_BOT_TOKEN",
        "TELEGRAM_CHAT_ID",
    ):
        assert key_name in ib["setup_instructions"]

    # 2. Outbound Gmail send + bidirectional verify + command sync (unconfigured -> 0, real IMAP -> parsed)
    send_res = client.post(
        "/api/v1/gmail/send",
        headers=op_hdrs,
        json={"to": "chief.safety@gmail.com", "subject": "Shift Status", "body": "Tunnel OK"},
    )
    assert send_res.status_code == 200
    assert send_res.json()["configured"] is False
    assert "mode" in send_res.json()

    sync_unconf = client.post("/api/v1/gmail/sync-commands", headers=op_hdrs)
    assert sync_unconf.status_code == 200
    assert sync_unconf.json()["configured"] is False
    assert sync_unconf.json()["commands_logged"] == 0

    from app import gmail_service

    class _DummySettings:
        gmail_token_json = ""
        gmail_sender = "ops@example.com"
        gmail_app_password = "abcd efgh ijkl mnop"

    with monkeypatch.context() as mp:
        mp.setattr(gmail_service, "get_settings", lambda: _DummySettings())
        mp.setattr(
            gmail_service,
            "_fetch_imap_sync",
            lambda *_args, **_kwargs: [
                {
                    "id": "42",
                    "subject": "[ACK] Heading Check",
                    "sender": "supervisor@mine.org",
                    "timestamp": "2026-12-06T00:00:00Z",
                    "snippet": "ACK confirmed",
                    "unread": True,
                    "keywords": ["ACK"],
                    "source": "gmail_imap",
                }
            ],
        )
        sync_res = client.post("/api/v1/gmail/sync-commands", headers=op_hdrs)
        assert sync_res.status_code == 200
        assert sync_res.json()["configured"] is True
        assert sync_res.json()["commands_logged"] == 1

    test_res = client.post("/api/v1/gmail/test", headers=op_hdrs)
    assert test_res.status_code == 200
    assert "smtp" in test_res.json()

    # 3. Squirt multi-channel alert dispatch + rate-limit guard
    sq1 = client.post(
        "/api/v1/ops/squirt-alert",
        headers=op_hdrs,
        json={"title": "Sudden Methane Alert", "message": "Evacuate Drift B", "severity": "CRITICAL", "node_id": "node_2"},
    )
    assert sq1.status_code == 200
    assert sq1.json()["dispatched"] is True
    assert set(sq1.json()["channels"].keys()) == {"gmail", "telegram", "webhook"}

    sq2 = client.post(
        "/api/v1/ops/squirt-alert",
        headers=op_hdrs,
        json={"title": "Rapid repeat", "message": "Repeat", "severity": "WARNING", "node_id": "node_1"},
    )
    assert sq2.status_code == 429

    # 4. Security audit masks secret values & admin-only enforced
    assert client.get("/api/v1/ops/security-audit", headers=op_hdrs).status_code == 403
    sec_res = client.get("/api/v1/ops/security-audit", headers=admin_hdrs)
    assert sec_res.status_code == 200
    sb = sec_res.json()
    assert "env_checklist" in sb
    assert "role_permissions" in sb
    assert all(
        "dev-device-key" not in str(v.get("preview", ""))
        for v in sb["env_checklist"].values()
    )

    # 5. Ops node command + host/DB telemetry
    cmd_res = client.post(
        "/api/v1/ops/node-command",
        headers=op_hdrs,
        json={"node_id": "node_1", "command": "PING", "reason": "Routine latency verify"},
    )
    assert cmd_res.status_code == 201
    assert cmd_res.json()["command"] == "PING"

    sys_res = client.get("/api/v1/ops/system-telemetry", headers=op_hdrs)
    assert sys_res.status_code == 200
    assert sys_res.json()["host"]["cpu_count"] >= 1


def test_worker_wearables_sos_scenario_escalation(client):
    from app.simulator import TelemetrySimulator

    op_hdrs = login_as(client, "operator", "Operator@1234")
    sim = TelemetrySimulator(seed=11)
    sim.scenario = "worker_sos"
    pair = sim.generate_pair()
    n2 = next(p for p in pair if p["node_id"] == "node_2")
    assert n2["readings"]["worker_sos_active"] is True
    assert n2["readings"]["worker_fall_detected"] is True

    ing = client.post(
        "/api/v1/telemetry/ingest",
        headers={"X-Device-Key": "core-cutters-dev-device-key"},
        json={
            "node_id": "node_2",
            "is_simulated": True,
            "scenario": "worker_sos",
            "readings": n2["readings"],
        },
    )
    assert ing.status_code == 201
    body = ing.json()
    assert body["risk_level"] == "CRITICAL"
    assert body["explainability"]["worker_vitals"]["sos_active"] is True
    assert body["explainability"]["worker_vitals"]["status"] == "CRITICAL"
    assert client.get("/api/v1/telemetry/simulator/status", headers=op_hdrs).status_code == 200
