"""Phase 10 tests: SHA-256 hash-chained tamper-evident audit ledger & What-If stress simulator."""

from sqlalchemy import text

from app.database import get_db
from app.models import AuditLog
from tests.conftest import login_as


def test_audit_hash_chain_verified_then_detects_tamper(client):
    admin_hdrs = login_as(client, "admin", "Admin@1234")

    # Generate several chained audit actions
    r1 = client.post(
        "/api/v1/sites",
        headers=admin_hdrs,
        json={"name": "Sector Gamma", "location": "Drift East 3", "description": "Chain test"},
    )
    assert r1.status_code == 201

    r2 = client.post(
        "/api/v1/devices/nodes/node_1/command",
        headers=admin_hdrs,
        json={"command": "BUZZER_TEST"},
    )
    assert r2.status_code == 201

    verify_ok = client.get("/api/v1/audit/verify", headers=admin_hdrs)
    assert verify_ok.status_code == 200
    body_ok = verify_ok.json()
    assert body_ok["status"] == "VERIFIED"
    assert body_ok["total_entries"] >= 2
    assert body_ok["broken_ids"] == []
    assert len(body_ok["chain_head_hash"]) == 64

    # Directly tamper with an AuditLog row in the active per-test database
    db_gen = client.app.dependency_overrides[get_db]()
    db = next(db_gen)
    try:
        row = db.query(AuditLog).filter(AuditLog.org_id == 1).order_by(AuditLog.id.asc()).first()
        assert row is not None
        tampered_id = row.id
        db.execute(
            text("UPDATE audit_logs SET details = 'TAMPERED DETAILS' WHERE id = :id"),
            {"id": tampered_id},
        )
        db.commit()
    finally:
        db_gen.close()

    verify_bad = client.get("/api/v1/audit/verify", headers=admin_hdrs)
    assert verify_bad.status_code == 200
    body_bad = verify_bad.json()
    assert body_bad["status"] == "TAMPERED"
    assert tampered_id in body_bad["broken_ids"]


def test_whatif_stress_test_simulator_strictly_isolated_from_live_data(client):
    op_hdrs = login_as(client, "operator", "Operator@1234")
    viewer_hdrs = login_as(client, "viewer", "Viewer@1234")

    # Ingest one genuine live packet
    live_res = client.post(
        "/api/v1/telemetry/ingest",
        headers={"X-Device-Key": "core-cutters-dev-device-key"},
        json={
            "node_id": "node_1",
            "is_simulated": False,
            "readings": {
                "mq4_adc": 610,
                "mq135_adc": 520,
                "mq2_adc": 560,
                "temp_c": 27.0,
                "humidity_pct": 60.0,
                "tilt_detected": False,
                "accel_x": 0.01,
                "accel_y": 0.0,
                "accel_z": 1.0,
                "gyro_x": 0.0,
                "gyro_y": 0.0,
                "gyro_z": 0.0,
                "piezo_adc": 110,
                "hx711_raw": 124500,
                "distance_cm": 185.0,
            },
        },
    )
    assert live_res.status_code == 201

    # Viewer cannot run stress-test
    v_res = client.post("/api/v1/telemetry/stress-test?scenario=METHANE_SURGE", headers=viewer_hdrs)
    assert v_res.status_code == 403

    # Operator triggers all three What-If scenarios
    for scenario in ("VENTILATION_FAILURE", "METHANE_SURGE", "ROOF_SAG_CASCADE"):
        st_res = client.post(
            f"/api/v1/telemetry/stress-test?scenario={scenario}",
            headers=op_hdrs,
        )
        assert st_res.status_code == 200
        st_body = st_res.json()
        assert st_body["is_simulated"] is True
        assert st_body["scenario"] == scenario
        assert len(st_body["generated"]) == 2
        assert all(pkt["is_simulated"] is True for pkt in st_body["generated"])

    # Live history must remain completely unpolluted (only 1 live packet)
    live_hist = client.get(
        "/api/v1/telemetry/history?node_id=node_1&mode=live",
        headers=viewer_hdrs,
    ).json()
    assert len(live_hist) == 1
    assert live_hist[0]["is_simulated"] is False

    # Audit ledger remains VERIFIED after stress test logging
    verify_res = client.get("/api/v1/audit/verify", headers=viewer_hdrs)
    assert verify_res.status_code == 200
    assert verify_res.json()["status"] == "VERIFIED"
