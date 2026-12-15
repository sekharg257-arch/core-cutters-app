"""Tests for ML anomaly detection, zero-MAD fallback, and explainability."""

from datetime import datetime, timezone

from app.ml_engine import DISCLAIMER, MIN_BASELINE_SAMPLES, analyze_telemetry
from app.sensor_health import DEFAULT_SENSOR_STATUS, evaluate_sensor_health
from app.simulator import TelemetrySimulator


def _build_normal_history(count: int = 12):
    sim = TelemetrySimulator(seed=7)
    now = datetime.now(timezone.utc)
    hist_n1 = []
    for _ in range(count):
        pkt = sim.generate_pair(dht11_node2_active=False)[0]
        h = evaluate_sensor_health(
            "node_1", pkt["readings"], DEFAULT_SENSOR_STATUS["node_1"], now, now=now
        )
        hist_n1.append({"readings": pkt["readings"], "health": h})
    return hist_n1


def test_insufficient_data_when_below_baseline_window():
    now = datetime.now(timezone.utc)
    hist = _build_normal_history(MIN_BASELINE_SAMPLES - 2)
    curr = hist[0]
    score, risk, exp = analyze_telemetry("node_1", curr["readings"], curr["health"], hist)
    assert score is None
    assert risk == "INSUFFICIENT_DATA"
    assert exp["disclaimer"] == DISCLAIMER


def test_normal_sample_scores_safe_and_anomaly_scores_critical():
    now = datetime.now(timezone.utc)
    hist = _build_normal_history(16)

    normal_pkt = TelemetrySimulator(seed=9).generate_pair()[0]["readings"]
    normal_h = evaluate_sensor_health(
        "node_1", normal_pkt, DEFAULT_SENSOR_STATUS["node_1"], now, now=now
    )
    score_n, risk_n, exp_n = analyze_telemetry("node_1", normal_pkt, normal_h, hist)
    assert score_n is not None
    assert risk_n == "SAFE"
    assert exp_n["disclaimer"] == DISCLAIMER

    # Inject severe combined gas + structural spike
    anomalous = dict(normal_pkt)
    anomalous["mq4_adc"] = 2900
    anomalous["piezo_adc"] = 2950
    anomalous["tilt_detected"] = True
    anom_h = evaluate_sensor_health(
        "node_1", anomalous, DEFAULT_SENSOR_STATUS["node_1"], now, now=now
    )
    score_a, risk_a, exp_a = analyze_telemetry("node_1", anomalous, anom_h, hist)
    assert score_a is not None and score_a > score_n
    assert risk_a == "CRITICAL"
    assert len(exp_a["top_contributors"]) > 0


def test_constant_baseline_zero_mad_handled_cleanly():
    now = datetime.now(timezone.utc)
    const_reading = {"mq2_adc": 500, "temp_c": None, "humidity_pct": None}
    const_h = evaluate_sensor_health(
        "node_2", const_reading, DEFAULT_SENSOR_STATUS["node_2"], now, now=now
    )
    hist = [{"readings": dict(const_reading), "health": const_h} for _ in range(12)]

    # Unchanged constant point should remain SAFE
    score_same, risk_same, _ = analyze_telemetry("node_2", const_reading, const_h, hist)
    assert score_same is not None
    assert risk_same == "SAFE"

    # Sudden departure from constant history should flag cleanly without ZeroDivisionError
    spike = {"mq2_adc": 2100, "temp_c": None, "humidity_pct": None}
    spike_h = evaluate_sensor_health(
        "node_2", spike, DEFAULT_SENSOR_STATUS["node_2"], now, now=now
    )
    score_diff, risk_diff, exp_diff = analyze_telemetry("node_2", spike, spike_h, hist)
    assert score_diff is not None
    assert risk_diff in ("WARNING", "CRITICAL")
    assert "shifted from constant baseline" in exp_diff["top_contributors"][0]["summary"]


def test_smoothed_short_window_normal_variance_no_false_alarm_and_twa_guard():
    from app.forecaster import generate_node_forecast

    now = datetime.now(timezone.utc)
    hist = []
    for i in range(12):
        delta = (i % 4 - 1.5) * 8.0
        rd = {
            "mq4_adc": 610 + delta,
            "mq135_adc": 535 + delta * 0.8,
            "mq2_adc": 575 + delta * 0.9,
            "temp_c": 27.5 + (i % 2) * 0.2,
            "humidity_pct": 62.0 + (i % 3) * 0.5,
            "tilt_detected": False,
            "accel_x": 0.01,
            "accel_y": -0.01,
            "accel_z": 1.0,
            "gyro_x": 0.02,
            "gyro_y": -0.02,
            "gyro_z": 0.0,
            "piezo_adc": 145 + (i % 3) * 6.0,
            "hx711_raw": 124500 + (i % 3) * 90.0,
            "distance_cm": 185.0 + (i % 2) * 0.2,
        }
        h = evaluate_sensor_health("node_1", rd, DEFAULT_SENSOR_STATUS["node_1"], now, now=now)
        hist.append({"timestamp": now, "readings": rd, "health": h})

    curr = dict(hist[-1]["readings"])
    curr["mq4_adc"] = 626
    curr["piezo_adc"] = 160
    curr_h = evaluate_sensor_health("node_1", curr, DEFAULT_SENSOR_STATUS["node_1"], now, now=now)
    score, risk, exp = analyze_telemetry("node_1", curr, curr_h, hist)
    assert score is not None
    assert risk == "SAFE"
    assert exp["model_is_synthetic"] is True
    assert "not field-validated" in exp["training_accuracy_note"].lower()
    assert exp["precursor_dynamics"]["experimental"] is True
    assert exp["exposure_and_fatigue"]["calibrated_ppm_required"] is True
    assert exp["exposure_and_fatigue"]["calibration_verified"] is False
    assert exp["exposure_and_fatigue"]["stel_15m_pct"] is None
    assert exp["exposure_and_fatigue"]["dose_status"] == "UNAVAILABLE_UNCALIBRATED"

    fc = generate_node_forecast([{"timestamp": now, "anomaly_score": score, "readings": curr} for _ in range(6)])
    assert fc["experimental"] is True
    assert "experimental" in fc["methodology_status"].lower()


def test_ml_optional_deps_manifest_and_leak_free_artifacts():
    from pathlib import Path
    import json

    backend_root = Path(__file__).resolve().parents[1]
    req_ml = (backend_root / "requirements-ml.txt").read_text(encoding="utf-8")
    assert "pandas" in req_ml and "openpyxl" in req_ml

    metrics_file = backend_root / "app" / "artifacts" / "core_cutters_clean" / "structural_convergence_noleak_metrics.json"
    metrics = json.loads(metrics_file.read_text(encoding="utf-8"))
    assert metrics["model_name"] == "StructuralConvergence_RF_NoLeakage"
    assert metrics["split_strategy"] == "panel_grouped_holdout"
    assert any("SP1-SP14" in item for item in metrics["excluded_leakage_features"])

    validator_src = (backend_root / "scripts" / "validate_splits_and_seed.py").read_text(encoding="utf-8")
    assert "C:/datasets" not in validator_src
    assert "--data-dir" in validator_src


def test_missing_rf_and_gitignored_clean_artifacts_fallback(tmp_path, monkeypatch, client):
    import shutil
    from app import ml_engine

    # 1. Verify runtime scoring degrades gracefully to unsupervised fallback when rf_mine_model.joblib is absent
    empty_artifacts = tmp_path / "artifacts"
    empty_clean = empty_artifacts / "core_cutters_clean"
    empty_clean.mkdir(parents=True)
    for meta_name in ("clean_models_manifest.json", "gpu_metrics.json", "structural_convergence_noleak_metrics.json"):
        src = ml_engine.CLEAN_ARTIFACTS_DIR / meta_name
        shutil.copy2(src, empty_clean / meta_name)

    try:
        with monkeypatch.context() as mp:
            mp.setattr(ml_engine, "ARTIFACTS_DIR", empty_artifacts)
            mp.setattr(ml_engine, "CLEAN_ARTIFACTS_DIR", empty_clean)
            ml_engine._load_rf_bundle.cache_clear()

            status = ml_engine.get_clean_models_status()
            assert status["runtime_rf_artifact"] == "FALLBACK_UNSUPERVISED_ONLY"
            assert status["manifest_present"] is True
            assert status["gpu_metrics_present"] is True
            assert status["noleak_metrics_present"] is True
            assert status["summary"]["missing_optional"] >= 10
            assert status["models"]["B_Panel_1_clean.joblib"]["leakage_warning"] is True
            assert status["models"]["structural_convergence_noleak.joblib"]["leakage_warning"] is False
            assert status["models"]["structural_convergence_noleak.joblib"]["status"] == "MISSING_OPTIONAL_ARTIFACT"

            res_joblib = ml_engine.load_optional_clean_artifact("B_Panel_1_clean.joblib")
            assert res_joblib["available"] is False
            assert res_joblib["status"] == "MISSING_OPTIONAL_ARTIFACT"
            assert res_joblib["fallback_active"] is True

            res_pt = ml_engine.load_optional_clean_artifact("vibrations_gru.pt")
            assert res_pt["available"] is False
            assert res_pt["fallback_active"] is True

            now = datetime.now(timezone.utc)
            rd = {
                "mq4_adc": 615,
                "mq135_adc": 535,
                "mq2_adc": 570,
                "temp_c": 27.5,
                "humidity_pct": 62.0,
                "tilt_detected": False,
                "accel_x": 0.01,
                "accel_y": -0.01,
                "accel_z": 1.0,
                "gyro_x": 0.0,
                "gyro_y": 0.0,
                "gyro_z": 0.0,
                "piezo_adc": 140,
                "hx711_raw": 124500,
                "distance_cm": 185.0,
            }
            h = evaluate_sensor_health("node_1", rd, DEFAULT_SENSOR_STATUS["node_1"], now, now=now)
            hist = [{"timestamp": now, "readings": rd, "health": h} for _ in range(12)]
            score, risk, exp = analyze_telemetry("node_1", rd, h, hist)
            assert score is not None and risk == "SAFE"
            assert exp["rf_probability"] == 0.0
    finally:
        ml_engine._load_rf_bundle.cache_clear()

    # 2. Verify /api/v1/ml/metrics exposes clean_models_status alignment summary
    from tests.conftest import login_as

    viewer_hdrs = login_as(client, "viewer", "Viewer@1234")
    resp = client.get("/api/v1/ml/metrics", headers=viewer_hdrs)
    assert resp.status_code == 200
    body = resp.json()
    assert "clean_models_status" in body
    assert body["clean_models_status"]["runtime_rf_artifact"] == "AVAILABLE"


