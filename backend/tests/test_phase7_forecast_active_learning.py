"""Phase 7 tests: 15-min forecast + Fukuzono 1/v, tree attribution, active learning, FFT & TinyML."""

from datetime import datetime, timedelta, timezone
import json

import numpy as np

from app.forecaster import analyze_piezo_fft, estimate_fukuzono_time_to_critical
from app.ml_engine import ARTIFACTS_DIR, _load_rf_bundle, get_model_metrics
from tests.conftest import login_as


def test_fukuzono_time_to_critical_and_15m_forecast_endpoint(client):
    viewer_hdrs = login_as(client, "viewer", "Viewer@1234")
    base_ts = datetime.now(timezone.utc) - timedelta(minutes=12)

    # Accelerating roof sag (distance_cm dropping faster and faster) + rising strain
    distances = [185.0, 184.5, 183.8, 182.8, 181.5, 179.8, 177.5, 174.5, 170.8, 166.2, 160.5, 154.0]
    for i, dist in enumerate(distances):
        r = client.post(
            "/api/v1/telemetry/ingest",
            headers={"X-Device-Key": "core-cutters-dev-device-key"},
            json={
                "node_id": "node_1",
                "is_simulated": False,
                "timestamp": (base_ts + timedelta(minutes=i)).isoformat(),
                "readings": {
                    "mq4_adc": 620 + i * 20,
                    "mq135_adc": 540 + i * 10,
                    "mq2_adc": 580 + i * 15,
                    "temp_c": 28.0,
                    "humidity_pct": 63.0,
                    "tilt_detected": False,
                    "accel_x": 0.02,
                    "accel_y": -0.01,
                    "accel_z": 1.0,
                    "gyro_x": 0.1,
                    "gyro_y": -0.1,
                    "gyro_z": 0.0,
                    "piezo_adc": 140 + i * 40,
                    "hx711_raw": 124500 + i * i * 120,
                    "distance_cm": dist,
                },
            },
        )
        assert r.status_code == 201

    f_resp = client.get("/api/v1/telemetry/forecast?node_id=node_1&mode=live", headers=viewer_hdrs)
    assert f_resp.status_code == 200, f_resp.text
    fc = f_resp.json()
    assert fc["available"] is True
    assert len(fc["points"]) == 5
    assert fc["points"][0]["step_min"] == 3
    assert fc["points"][-1]["step_min"] == 15
    for pt in fc["points"]:
        assert pt["lower"] <= pt["predicted"] <= pt["upper"]
    assert fc["estimated_time_to_critical_min"] is not None
    assert fc["estimated_time_to_critical_min"] > 0

    # Unit check on direct Fukuzono helper
    t_min = np.arange(len(distances), dtype=float)
    ttc = estimate_fukuzono_time_to_critical(t_min, np.asarray(distances), direction="decreasing")
    assert ttc is not None and 0.5 <= ttc <= 240.0


def test_tree_feature_attributions_and_microseismic_fft(client):
    operator_hdrs = login_as(client, "operator", "Operator@1234")
    client.post(
        "/api/v1/telemetry/simulator/control",
        headers=operator_hdrs,
        json={"running": True, "scenario": "normal", "interval_seconds": 2.5},
    )
    for _ in range(12):
        assert client.post("/api/v1/telemetry/simulator/pulse", headers=operator_hdrs).status_code == 200

    client.post(
        "/api/v1/telemetry/simulator/control",
        headers=operator_hdrs,
        json={"running": True, "scenario": "critical_combined", "interval_seconds": 2.5},
    )
    res = client.post("/api/v1/telemetry/simulator/pulse", headers=operator_hdrs).json()
    exp = res["generated"][0]["explainability"]
    assert "feature_attributions" in exp
    assert len(exp["feature_attributions"]) >= 1
    assert all("impact_pct" in item for item in exp["feature_attributions"])
    assert "microseismic_fft" in exp

    # High-frequency alternating piezo oscillation triggers microfracture_flag
    hf_signal = [140.0 + (320.0 if i % 2 == 0 else -320.0) for i in range(16)]
    fft_res = analyze_piezo_fft(hf_signal, sample_rate_hz=10.0)
    assert fft_res["available"] is True
    assert fft_res["microfracture_flag"] is True
    assert fft_res["high_freq_energy_ratio"] >= 0.45


def test_active_learning_feedback_retrain_and_esp32_export(client):
    admin_hdrs = login_as(client, "admin", "Admin@1234")
    operator_hdrs = login_as(client, "operator", "Operator@1234")
    viewer_hdrs = login_as(client, "viewer", "Viewer@1234")

    # Generate critical alert via 2 consecutive pulses
    for _ in range(12):
        client.post("/api/v1/telemetry/simulator/pulse", headers=operator_hdrs)
    client.post(
        "/api/v1/telemetry/simulator/control",
        headers=operator_hdrs,
        json={"running": True, "scenario": "critical_combined", "interval_seconds": 2.5},
    )
    client.post("/api/v1/telemetry/simulator/pulse", headers=operator_hdrs)
    client.post("/api/v1/telemetry/simulator/pulse", headers=operator_hdrs)

    alerts = client.get("/api/v1/alerts", headers=viewer_hdrs).json()
    assert len(alerts) >= 1
    alert_id = alerts[0]["id"]

    # Viewer cannot submit feedback; Operator can
    assert (
        client.post(
            f"/api/v1/alerts/{alert_id}/feedback",
            headers=viewer_hdrs,
            json={"label": "CONFIRMED_HAZARD"},
        ).status_code
        == 403
    )
    fb = client.post(
        f"/api/v1/alerts/{alert_id}/feedback",
        headers=operator_hdrs,
        json={"label": "CONFIRMED_HAZARD", "notes": "Verified methane + roof vibration"},
    )
    assert fb.status_code == 201, fb.text
    assert fb.json()["label"] == "CONFIRMED_HAZARD"

    alerts_after = client.get("/api/v1/alerts", headers=viewer_hdrs).json()
    assert alerts_after[0]["feedback_label"] == "CONFIRMED_HAZARD"

    # Non-admin cannot retrain
    assert client.post("/api/v1/ml/retrain", headers=operator_hdrs).status_code == 403

    # Active F1 is already 1.0 -> retrain evaluates and does not swap when F1 doesn't improve
    retrain_no_swap = client.post("/api/v1/ml/retrain", headers=admin_hdrs)
    assert retrain_no_swap.status_code == 200, retrain_no_swap.text
    assert retrain_no_swap.json()["swapped"] is False
    assert retrain_no_swap.json()["feedback_samples_used"] >= 1

    # Simulate an older lower-F1 model metric to verify hot-swap when F1 strictly improves
    tracked = ("rf_mine_model.joblib", "rf_subsidence_model.pkl", "model_metrics.json")
    snapshots = {
        name: (ARTIFACTS_DIR / name).read_bytes()
        for name in tracked
        if (ARTIFACTS_DIR / name).is_file()
    }
    metrics_path = ARTIFACTS_DIR / "model_metrics.json"
    orig_metrics = metrics_path.read_text(encoding="utf-8")
    try:
        lower = json.loads(orig_metrics)
        lower["f1_macro"] = 0.80
        metrics_path.write_text(json.dumps(lower), encoding="utf-8")
        get_model_metrics.cache_clear()

        retrain_swap = client.post("/api/v1/ml/retrain", headers=admin_hdrs)
        assert retrain_swap.status_code == 200
        assert retrain_swap.json()["swapped"] is True
        assert retrain_swap.json()["new_f1"] > 0.80
    finally:
        for name, data in snapshots.items():
            (ARTIFACTS_DIR / name).write_bytes(data)
        _load_rf_bundle.cache_clear()
        get_model_metrics.cache_clear()

    # ESP32 TinyML header export
    hdr_resp = client.get("/api/v1/ml/export-esp32-header", headers=viewer_hdrs)
    assert hdr_resp.status_code == 200
    assert "predict_hazard_class" in hdr_resp.text
    assert "#ifndef CORE_CUTTERS_TINYML_H" in hdr_resp.text
