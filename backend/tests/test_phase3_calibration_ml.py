"""Phase 3 tests: Node zero/tare calibration preprocessing and ML transparency metadata."""

from tests.conftest import login_as


def test_node_calibration_offsets_preprocessing_and_ml_transparency(client):
    operator_hdrs = login_as(client, "operator", "Operator@1234")
    viewer_hdrs = login_as(client, "viewer", "Viewer@1234")

    # Viewer cannot calibrate nodes
    assert (
        client.post(
            "/api/v1/devices/nodes/node_1/calibrate",
            headers=viewer_hdrs,
            json={"auto_zero_from_latest": True},
        ).status_code
        == 403
    )

    # Ingest 12 baseline packets for node_1
    base_readings = {
        "mq4_adc": 620,
        "mq135_adc": 540,
        "mq2_adc": 580,
        "temp_c": 27.0,
        "humidity_pct": 62.0,
        "tilt_detected": False,
        "accel_x": 0.01,
        "accel_y": -0.01,
        "accel_z": 1.0,
        "gyro_x": 0.1,
        "gyro_y": -0.1,
        "gyro_z": 0.0,
        "piezo_adc": 140,
        "hx711_raw": 124500,
        "distance_cm": 185.0,
    }
    for i in range(12):
        rd = dict(base_readings)
        rd["mq4_adc"] = 620 + (i % 3)
        rd["mq135_adc"] = 540 + (i % 3)
        rd["mq2_adc"] = 580 + (i % 3)
        rd["hx711_raw"] = 124500 + (i % 4)
        res = client.post(
            "/api/v1/telemetry/ingest",
            headers={"X-Device-Key": "core-cutters-dev-device-key"},
            json={"node_id": "node_1", "is_simulated": False, "readings": rd},
        )
        assert res.status_code == 201

    # Check ML transparency fields on scored packet
    latest_before = client.get("/api/v1/telemetry/latest?mode=live", headers=viewer_hdrs).json()["node_1"]
    exp = latest_before["explainability"]
    assert exp["model_name"]
    assert exp["model_version"] == "2.1.0"
    assert isinstance(exp["confidence"], float)
    assert exp["confidence"] > 0.0

    # Store explicit calibration baseline (load-cell tare, roof distance, clean-air gas ADC)
    cal_resp = client.post(
        "/api/v1/devices/nodes/node_1/calibrate",
        headers=operator_hdrs,
        json={
            "hx711_tare": 124500,
            "distance_baseline_cm": 185.0,
            "mq4_baseline_adc": 620,
            "mq135_baseline_adc": 540,
            "mq2_baseline_adc": 580,
        },
    )
    assert cal_resp.status_code == 200, cal_resp.text
    assert cal_resp.json()["calibration"]["hx711_tare"] == 124500.0

    # Next raw packet has healthy raw values (635, 124650, 183.5)
    # Sensor health checks RAW values (GOOD, not ADC rail 0), while ML/stored readings reflect zeroed offsets
    after_cal = client.post(
        "/api/v1/telemetry/ingest",
        headers={"X-Device-Key": "core-cutters-dev-device-key"},
        json={
            "node_id": "node_1",
            "is_simulated": False,
            "readings": {
                **base_readings,
                "mq4_adc": 635,
                "mq135_adc": 545,
                "mq2_adc": 580,
                "hx711_raw": 124650,
                "distance_cm": 183.5,
            },
        },
    )
    assert after_cal.status_code == 201, after_cal.text
    body = after_cal.json()
    assert body["readings"]["mq4_adc"] == 15.0
    assert body["readings"]["mq2_adc"] == 0.0
    assert body["readings"]["hx711_raw"] == 150.0
    assert body["readings"]["distance_cm"] == -1.5
    assert body["health"]["sensors"]["mq2_adc"]["status"] == "GOOD"
    assert body["health"]["sensors"]["ultrasonic_cm"]["status"] == "GOOD"
    assert body["explainability"]["calibration_applied"] is True

    # Auto-zero from latest and reset
    auto_cal = client.post(
        "/api/v1/devices/nodes/node_1/calibrate",
        headers=operator_hdrs,
        json={"auto_zero_from_latest": True},
    )
    assert auto_cal.status_code == 200
    assert auto_cal.json()["calibration"]["mq4_baseline_adc"] == 635.0

    reset = client.delete("/api/v1/devices/nodes/node_1/calibrate", headers=operator_hdrs)
    assert reset.status_code == 200
    assert reset.json()["calibration"] == {}
