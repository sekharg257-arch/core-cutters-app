"""Tests for real UCI public dataset benchmarks, model provenance, and API surfacing."""

import csv
import json

from app.ml_engine import ARTIFACTS_DIR, get_model_metrics, get_real_dataset_metrics
from scripts.train_real_datasets import load_custom_csv
from tests.conftest import login_as


def test_real_dataset_metrics_artifact_and_provenance():
    real_path = ARTIFACTS_DIR / "real_dataset_metrics.json"
    assert real_path.is_file(), "Expected real_dataset_metrics.json to be generated."

    data = json.loads(real_path.read_text(encoding="utf-8"))
    assert data["split_strategy"] == "stratified_80_20"
    datasets = data["datasets"]
    assert "uci_seismic_bumps" in datasets
    assert "uci_gas_sensor_drift" in datasets

    for key in ("uci_seismic_bumps", "uci_gas_sensor_drift"):
        ds = datasets[key]
        assert ds["sample_count"] > 500
        assert ds["dataset_source"].startswith("https://archive.ics.uci.edu/")
        for metric_name in ("accuracy", "precision_macro", "recall_macro", "f1_macro", "roc_auc"):
            assert 0.0 <= float(ds[metric_name]) <= 1.0
        assert "optimal_threshold" in ds and 0.1 <= float(ds["optimal_threshold"]) <= 0.9
        assert "calibrated_f1_macro" in ds and 0.0 <= float(ds["calibrated_f1_macro"]) <= 1.0
        assert isinstance(ds["confusion_matrix"], list) and len(ds["confusion_matrix"]) >= 2

    model_metrics = get_model_metrics()
    assert "data_provenance" in model_metrics
    prov = model_metrics["data_provenance"]
    assert "UCI Seismic Bumps" in prov["calibration_priors_from"]
    assert prov["strict_simulation_separation"] is True


def test_ml_metrics_endpoint_exposes_real_dataset_metrics(client):
    get_real_dataset_metrics.cache_clear()
    viewer_hdrs = login_as(client, "viewer", "Viewer@1234")
    res = client.get("/api/v1/ml/metrics", headers=viewer_hdrs)
    assert res.status_code == 200
    body = res.json()

    assert "metrics" in body
    assert "real_dataset_metrics" in body
    assert "dataset_audit" in body
    assert len(body["dataset_audit"].get("included_datasets", [])) >= 6
    assert len(body["dataset_audit"].get("excluded_files", [])) >= 2
    real = body["real_dataset_metrics"]
    assert "uci_seismic_bumps" in real["datasets"]
    assert "uci_gas_sensor_drift" in real["datasets"]
    assert real["summary"]["datasets_evaluated"] >= 2


def test_real_datasets_custom_csv_loader(tmp_path):
    csv_file = tmp_path / "esp32_export.csv"
    headers = [
        "risk_level",
        "mq4_adc",
        "mq135_adc",
        "mq2_adc",
        "temp_c",
        "humidity_pct",
        "piezo_adc",
        "hx711_raw",
        "distance_cm",
        "accel_mag",
        "gyro_mag",
    ]
    with csv_file.open("w", encoding="utf-8", newline="") as f:
        w = csv.writer(f)
        w.writerow(headers)
        for i in range(20):
            w.writerow(["SAFE", 610 + i, 530, 560, 28.0, 62.0, 140, 124500, 185.0, 1.0, 0.2])
        for i in range(15):
            w.writerow(["CRITICAL", 2800 + i * 10, 1900, 2400, 34.0, 70.0, 2200, 190000, 140.0, 1.6, 32.0])

    X, y, src = load_custom_csv(csv_file)
    assert len(X) == 35
    assert set(y.tolist()) == {"SAFE", "CRITICAL"}
    assert "esp32_export.csv" in src


def test_ml_explainability_includes_rolling_cross_sensor_and_calibration(client):
    viewer_hdrs = login_as(client, "viewer", "Viewer@1234")
    # Ingest 12 baseline packets then a hazard packet to inspect full calibrated explainability
    for i in range(12):
        client.post(
            "/api/v1/telemetry/ingest",
            headers={"X-Device-Key": "core-cutters-dev-device-key"},
            json={
                "node_id": "node_1",
                "is_simulated": False,
                "readings": {
                    "mq4_adc": 620 + (i % 3),
                    "mq135_adc": 540,
                    "mq2_adc": 570,
                    "temp_c": 28.0,
                    "humidity_pct": 63.0,
                    "tilt_detected": False,
                    "accel_x": 0.01,
                    "accel_y": -0.01,
                    "accel_z": 1.0,
                    "gyro_x": 0.1,
                    "gyro_y": 0.0,
                    "gyro_z": 0.0,
                    "piezo_adc": 140,
                    "hx711_raw": 124500,
                    "distance_cm": 185.0,
                },
            },
        )
    haz = client.post(
        "/api/v1/telemetry/ingest",
        headers={"X-Device-Key": "core-cutters-dev-device-key"},
        json={
            "node_id": "node_1",
            "is_simulated": False,
            "readings": {
                "mq4_adc": 2650,
                "mq135_adc": 1650,
                "mq2_adc": 2200,
                "temp_c": 31.0,
                "humidity_pct": 66.0,
                "tilt_detected": True,
                "accel_x": 0.35,
                "accel_y": -0.25,
                "accel_z": 1.32,
                "gyro_x": 3.5,
                "gyro_y": -2.0,
                "gyro_z": 1.2,
                "piezo_adc": 1950,
                "hx711_raw": 165000,
                "distance_cm": 152.0,
            },
        },
    )
    assert haz.status_code == 201
    exp = haz.json()["explainability"]
    assert exp["calibration_method"] == "temperature_balanced_rf"
    assert exp["cross_sensor_features"]["gas_composite_ratio"] > 1.5
    assert exp["cross_sensor_features"]["structural_energy_index"] > 1.0
    assert exp["rolling_temporal_features"]["short_delta_3"] > 0.5
    assert exp["rolling_temporal_features"]["medium_delta_10"] > 0.5
    assert exp["rolling_temporal_features"]["max_mad_z"] > 3.0
    assert client.get("/api/v1/telemetry/forecast?node_id=node_1&mode=live", headers=viewer_hdrs).status_code == 200


def test_extra_trees_and_gbdt_classifiers():
    import numpy as np
    from app.rf_forest import NumpyExtraTreesClassifier, NumpyGradientBoostingClassifier

    rng = np.random.default_rng(7)
    X_neg = rng.normal(loc=0.0, scale=0.4, size=(60, 4))
    X_pos = rng.normal(loc=2.5, scale=0.4, size=(40, 4))
    X = np.vstack([X_neg, X_pos])
    y = np.asarray(["NOMINAL"] * 60 + ["HAZARD"] * 40)

    for clf in (
        NumpyExtraTreesClassifier(n_estimators=25, max_depth=6, random_state=7),
        NumpyGradientBoostingClassifier(n_estimators=20, max_depth=3, random_state=7),
    ):
        clf.fit(X, y)
        proba = clf.predict_proba(X)
        assert proba.shape == (100, 2)
        assert np.allclose(np.sum(proba, axis=1), 1.0, atol=1e-5)
        preds = clf.predict(X)
        assert float(np.mean(preds == y)) >= 0.90


def test_sparse_xlsx_and_zero_leakage_imputer(tmp_path):
    import zipfile
    import numpy as np
    from app.dataset_audit import fit_fold_imputer, iter_xlsx_rows, transform_with_imputer

    xlsx_path = tmp_path / "sparse_panel.xlsx"
    sheet_xml = (
        '<?xml version="1.0" encoding="UTF-8"?>'
        '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
        "<sheetData>"
        '<row r="1"><c r="A1" t="inlineStr"><is><t>LC3</t></is></c>'
        '<c r="B1" t="inlineStr"><is><t>LC4</t></is></c>'
        '<c r="C1" t="inlineStr"><is><t>SP1</t></is></c></row>'
        '<row r="2"><c r="A2"><v>120.5</v></c><c r="C2"><v>42.0</v></c></row>'
        "</sheetData></worksheet>"
    )
    with zipfile.ZipFile(xlsx_path, "w") as zf:
        zf.writestr("xl/worksheets/sheet1.xml", sheet_xml)

    header, rows = iter_xlsx_rows(xlsx_path)
    assert header == ["LC3", "LC4", "SP1"]
    assert len(rows) == 1
    assert rows[0][0] == 120.5
    assert rows[0][1] is None  # Sparse omitted B2 must stay None, never shifted
    assert rows[0][2] == 42.0

    X_train = np.array([[10.0, 20.0], [14.0, np.nan], [18.0, 30.0]])
    X_test = np.array([[np.nan, 40.0]])
    imp = fit_fold_imputer(X_train)
    assert imp["medians"][0] == 14.0
    assert imp["medians"][1] == 25.0
    assert imp["missing_cols"] == [1]

    X_tr_imp = transform_with_imputer(X_train, imp)
    X_te_imp = transform_with_imputer(X_test, imp)
    assert X_tr_imp.shape == (3, 3)  # 2 cols + 1 missingness flag column for col 1
    assert X_te_imp[0, 0] == 14.0
    assert X_te_imp[0, 2] == 0.0


def test_chronological_split_and_audit_exclusions():
    import numpy as np
    from app.dataset_audit import AUDIT_REPORT_PATH, chronological_split_indices

    tr, va, te = chronological_split_indices(100, train_frac=0.60, val_frac=0.20)
    assert len(tr) == 60 and len(va) == 20 and len(te) == 20
    assert int(tr[-1]) < int(va[0]) and int(va[-1]) < int(te[0])
    assert set(tr).isdisjoint(va) and set(va).isdisjoint(te)

    assert AUDIT_REPORT_PATH.is_file(), "Expected dataset_audit_report.json artifact."
    report = json.loads(AUDIT_REPORT_PATH.read_text(encoding="utf-8"))
    excluded_names = {entry["file"] for entry in report["excluded_files"]}
    assert any("per-capita-carbon-monoxide-emissions-from-industry.csv" in f for f in excluded_names)
    assert any("download_cmm_emissions.xlsx" in f for f in excluded_names)


def test_extended_real_dataset_benchmarks_and_model_comparison(client):
    real_path = ARTIFACTS_DIR / "real_dataset_metrics.json"
    data = json.loads(real_path.read_text(encoding="utf-8"))
    datasets = data["datasets"]
    for key in (
        "uci_seismic_bumps",
        "uci_gas_sensor_drift",
        "polish_coal_mine_methane",
        "panel_structural_loading",
        "environmental_telemetry_drift",
        "structural_vibration_windows",
    ):
        assert key in datasets, f"Missing benchmark dataset entry {key}"
        ds = datasets[key]
        assert ds["selected_model"] in {"random_forest", "extra_trees", "gradient_boosting"}
        assert "model_comparison" in ds and set(ds["model_comparison"].keys()) == {
            "random_forest",
            "extra_trees",
            "gradient_boosting",
        }
        assert 0.0 <= float(ds["roc_auc"]) <= 1.0
        assert 0.0 <= float(ds["isolation_forest_roc_auc"]) <= 1.0

    # Strict panel isolation invariant
    panel_ds = datasets["panel_structural_loading"]
    assert set(panel_ds["train_panels"]).isdisjoint(panel_ds["val_panels"])
    assert set(panel_ds["train_panels"]).isdisjoint(panel_ds["test_panels"])
    assert set(panel_ds["val_panels"]).isdisjoint(panel_ds["test_panels"])


def test_precursor_dynamics_5m_15m_and_null_safety():
    from datetime import datetime, timedelta, timezone
    from app.ml_engine import _extract_precursor_dynamics
    from app.sensor_health import DEFAULT_SENSOR_STATUS, evaluate_sensor_health

    t0 = datetime(2026, 12, 6, 8, 0, 0, tzinfo=timezone.utc)
    hist = []
    # 15 samples spaced 1 minute apart: accelerating CH4 rise + accelerating roof convergence
    # Also inject NULL, NaN, and pinned fault (0 / 4095 / -1) values on selected frames
    for m in range(15):
        ts = t0 + timedelta(minutes=m)
        mq4 = 620.0 + 3.0 * (m ** 2)       # accelerating: 620 -> 1208 (below hard crit 2400)
        dist = 185.0 - 0.055 * (m ** 2)    # accelerating roof sag: 185 -> 174.2 cm (above hard crit 155)
        rd = {
            "mq4_adc": float("nan") if m == 6 else (4095 if m == 8 else mq4),
            "mq135_adc": 540.0 + 1.5 * m,
            "mq2_adc": 0 if m == 7 else 570.0 + 2.0 * (m ** 2),
            "temp_c": None,
            "humidity_pct": None,
            "tilt_detected": False,
            "accel_x": 0.01,
            "accel_y": -0.01,
            "accel_z": 1.0 + 0.004 * m,
            "gyro_x": 0.1,
            "gyro_y": 0.0,
            "gyro_z": 0.0,
            "piezo_adc": 140.0 + 2.5 * (m ** 2),
            "hx711_raw": 124500.0 + 40.0 * (m ** 2),
            "distance_cm": -1.0 if m == 9 else dist,
        }
        h = evaluate_sensor_health("node_1", rd, DEFAULT_SENSOR_STATUS["node_1"], ts, now=ts)
        hist.append({"timestamp": ts, "readings": rd, "health": h})

    curr_ts = t0 + timedelta(minutes=15)
    curr_feats = {
        "mq4_adc": 620.0 + 3.0 * (15 ** 2),      # 1295.0 (still below critical)
        "mq135_adc": 562.5,
        "mq2_adc": 570.0 + 2.0 * (15 ** 2),      # 1020.0
        "piezo_adc": 140.0 + 2.5 * (15 ** 2),    # 702.5
        "hx711_raw": 124500.0 + 40.0 * (15 ** 2),
        "distance_cm": 185.0 - 0.055 * (15 ** 2),  # 172.625
        "accel_mag": 1.06,
        "gyro_mag": 0.1,
    }
    curr_h = evaluate_sensor_health(
        "node_1",
        {**curr_feats, "temp_c": 28.0, "humidity_pct": 63.0, "tilt_detected": False, "accel_x": 0.01, "accel_y": 0.0, "accel_z": 1.06, "gyro_x": 0.1, "gyro_y": 0.0, "gyro_z": 0.0},
        DEFAULT_SENSOR_STATUS["node_1"],
        curr_ts,
        now=curr_ts,
    )

    prec = _extract_precursor_dynamics(
        denoised_feats=curr_feats,
        history_records=hist,
        health_sensors=curr_h["sensors"],
        packet_timestamp=curr_ts,
    )
    assert prec["timestamp_mode"] == "real_timestamps"
    assert prec["precursor_active"] is True
    assert prec["pre_threshold_lead"] is True
    assert prec["overall_urgency"] >= 0.58
    assert "mq4_adc" in prec["accelerating_channels"]
    assert "distance_cm" in prec["accelerating_channels"]

    mq4_dyn = prec["channels"]["mq4_adc"]
    assert mq4_dyn["slope_5m"] > mq4_dyn["slope_15m"] > 0.0
    assert mq4_dyn["accel_15m"] > 0.0
    assert mq4_dyn["below_critical_cutoff"] is True

    dist_dyn = prec["channels"]["distance_cm"]
    assert dist_dyn["slope_5m"] < dist_dyn["slope_15m"] < 0.0
    assert dist_dyn["accel_15m"] < 0.0
    assert dist_dyn["below_critical_cutoff"] is True

    # Missing/uniform timestamp fallback should still populate finite precursor fields without crashing
    hist_no_ts = [{"readings": item["readings"], "health": item["health"]} for item in hist]
    prec_fallback = _extract_precursor_dynamics(
        denoised_feats=curr_feats,
        history_records=hist_no_ts,
        health_sensors=curr_h["sensors"],
        packet_timestamp=None,
    )
    assert prec_fallback["timestamp_mode"] == "sample_window_fallback"
    assert prec_fallback["channels"]["mq4_adc"]["samples"] == 14  # excluded 1 NaN + 1 pinned 4095


def test_early_recall_warning_on_gradual_accelerating_trend_vs_flat_and_spike():
    from datetime import datetime, timedelta, timezone
    from app.ml_engine import EARLY_RECALL_CONFIG, analyze_telemetry
    from app.sensor_health import DEFAULT_SENSOR_STATUS, evaluate_sensor_health

    t0 = datetime(2026, 12, 6, 9, 0, 0, tzinfo=timezone.utc)
    base_rd = {
        "mq4_adc": 620.0,
        "mq135_adc": 540.0,
        "mq2_adc": 575.0,
        "temp_c": 28.0,
        "humidity_pct": 63.0,
        "tilt_detected": False,
        "accel_x": 0.01,
        "accel_y": -0.01,
        "accel_z": 1.0,
        "gyro_x": 0.1,
        "gyro_y": -0.1,
        "gyro_z": 0.0,
        "piezo_adc": 140.0,
        "hx711_raw": 124500.0,
        "distance_cm": 185.0,
    }

    # 1. Flat baseline stays SAFE
    flat_hist = []
    for i in range(14):
        ts = t0 + timedelta(minutes=i)
        rd = {**base_rd, "mq4_adc": 620.0 + (i % 3) * 2.0, "distance_cm": 185.0 - (i % 2) * 0.2}
        h = evaluate_sensor_health("node_1", rd, DEFAULT_SENSOR_STATUS["node_1"], ts, now=ts)
        flat_hist.append({"timestamp": ts, "readings": rd, "health": h})

    ts_flat = t0 + timedelta(minutes=14)
    h_flat = evaluate_sensor_health("node_1", base_rd, DEFAULT_SENSOR_STATUS["node_1"], ts_flat, now=ts_flat)
    score_flat, risk_flat, exp_flat = analyze_telemetry(
        "node_1", base_rd, h_flat, flat_hist, packet_timestamp=ts_flat
    )
    assert score_flat is not None
    assert risk_flat == "SAFE"
    assert exp_flat["precursor_dynamics"]["precursor_active"] is False

    # 2. Isolated single-frame glitch stays SAFE (smoothed by denoiser)
    glitch_rd = {**base_rd, "mq4_adc": 940.0}
    h_glitch = evaluate_sensor_health("node_1", glitch_rd, DEFAULT_SENSOR_STATUS["node_1"], ts_flat, now=ts_flat)
    _, risk_glitch, exp_glitch = analyze_telemetry(
        "node_1", glitch_rd, h_glitch, flat_hist, packet_timestamp=ts_flat
    )
    assert risk_glitch == "SAFE"
    assert "mq4_adc" in exp_glitch["noise_filtered_channels"]

    # 3. Gradual accelerating pre-accident trajectory while values are still sub-critical -> early WARNING
    ramp_hist = list(flat_hist[:8])
    for step in range(1, 8):
        ts = t0 + timedelta(minutes=7 + step)
        rd = {
            **base_rd,
            "mq4_adc": 620.0 + 9.0 * (step ** 2),          # reaches 1061 (well below critical ~2400)
            "mq2_adc": 575.0 + 7.5 * (step ** 2),          # reaches 942
            "distance_cm": 185.0 - 0.18 * (step ** 2),     # reaches 176.18 cm (well above critical ~155)
            "hx711_raw": 124500.0 + 180.0 * (step ** 2),
        }
        h = evaluate_sensor_health("node_1", rd, DEFAULT_SENSOR_STATUS["node_1"], ts, now=ts)
        ramp_hist.append({"timestamp": ts, "readings": rd, "health": h})

    ts_ramp = t0 + timedelta(minutes=15)
    rd_ramp = {
        **base_rd,
        "mq4_adc": 620.0 + 9.0 * (8 ** 2),          # 1196.0
        "mq2_adc": 575.0 + 7.5 * (8 ** 2),          # 1055.0
        "distance_cm": 185.0 - 0.18 * (8 ** 2),     # 173.48 cm
        "hx711_raw": 124500.0 + 180.0 * (8 ** 2),   # 136020
    }
    h_ramp = evaluate_sensor_health("node_1", rd_ramp, DEFAULT_SENSOR_STATUS["node_1"], ts_ramp, now=ts_ramp)
    score_ramp, risk_ramp, exp_ramp = analyze_telemetry(
        "node_1",
        rd_ramp,
        h_ramp,
        ramp_hist,
        thresholds={"early_recall_sensitivity": EARLY_RECALL_CONFIG["sensitivity_multiplier"]},
        packet_timestamp=ts_ramp,
    )
    assert score_ramp is not None and score_ramp > score_flat
    assert risk_ramp in ("WARNING", "CRITICAL")
    assert exp_ramp["precursor_dynamics"]["precursor_active"] is True
    assert exp_ramp["precursor_dynamics"]["pre_threshold_lead"] is True
    assert set(exp_ramp["detector_breakdown"].keys()) == {"isolation_forest", "pca_residual", "temporal_roc"}
    assert "rolling_temporal_features" in exp_ramp
    assert "cross_sensor_features" in exp_ramp


def test_wearable_hri_cross_domain_fusion_and_dispatch(client):
    """Verify Smart Helmet wearable ingestion, HRI compound hazard fusion, auto-evac, and HRI command dispatch."""
    dev_headers = {"X-Device-Key": "core-cutters-dev-device-key"}
    headers = login_as(client, "admin", "Admin@1234")

    # 1. Provision a wearable_hri Smart Helmet node
    prov_resp = client.post(
        "/api/v1/nodes",
        headers=headers,
        json={
            "node_id": "helmet_09",
            "name": "Miner A. Verma — Heading 4",
            "location_label": "Panel B Heading 4",
            "profile": "wearable_hri",
        },
    )
    assert prov_resp.status_code in (200, 201), prov_resp.text

    # 2. Ingest wearable telemetry with gas elevation + physio stress + SOS trigger
    ingest_resp = client.post(
        "/api/v1/telemetry/ingest",
        headers=dev_headers,
        json={
            "node_id": "helmet_09",
            "node_type": "wearable",
            "lora_rssi": -78,
            "lora_snr": 6.5,
            "battery_pct": 84.0,
            "anchor_rssi_map": {"node_1_portal": -92, "node_3_deep_face": -63},
            "readings": {
                "worker_id": "MINER-09",
                "worker_name": "A. Verma",
                "vest_link_mode": "esp_now",
                "ch4_ppm": 9500.0,
                "co_ppm": 80.0,
                "h2s_ppm": 12.0,
                "temperature_c": 35.5,
                "humidity_pct": 82.0,
                "heart_rate_bpm": 146.0,
                "spo2_pct": 91.5,
                "body_temp_c": 38.2,
                "sos_pressed": True,
            },
        },
    )
    assert ingest_resp.status_code in (200, 201), ingest_resp.text
    pkt = ingest_resp.json()
    assert pkt["risk_level"] == "CRITICAL"

    hri = pkt["explainability"].get("hri_worker_assessment")
    assert hri is not None
    assert hri["available"] is True
    assert hri["worker_id"] == "MINER-09"
    assert hri["worker_name"] == "A. Verma"
    assert hri["vest_link_mode"] == "esp_now"
    assert hri["localized_zone"] == "Deep Face / Zone C"
    assert hri["strongest_anchor"] == "node_3_deep_face"
    assert len(hri["compound_hazards"]) >= 1
    assert hri["sos_pressed"] is True
    assert hri["status"] == "CRITICAL"
    assert hri["recommended_hri_action"] == "ACK_SOS_RESCUE_DISPATCHED"

    exp_fat = pkt["explainability"].get("exposure_and_fatigue")
    assert exp_fat is not None
    assert exp_fat["stel_15m_pct"] >= 100.0
    assert exp_fat["heat_fatigue_score"] >= 50.0
    assert exp_fat["dose_status"] == "CRITICAL"

    # 3. Verify Digital Tag-Board muster & Incident Black-Box timeline endpoints
    muster_resp = client.get("/api/v1/ops/muster", headers=headers)
    assert muster_resp.status_code == 200, muster_resp.text
    muster = muster_resp.json()
    assert muster["evacuation_active"] is True
    assert muster["active_underground_count"] >= 1
    worker_row = next(w for w in muster["workers"] if w["node_id"] == "helmet_09")
    assert worker_row["localized_zone"] == "Deep Face / Zone C"
    assert worker_row["status"] == "SOS_CRITICAL"
    assert worker_row["stel_15m_pct"] >= 100.0

    bb_resp = client.get("/api/v1/ops/incident-blackbox?node_id=helmet_09&minutes=10", headers=headers)
    assert bb_resp.status_code == 200, bb_resp.text
    bb = bb_resp.json()
    assert bb["available"] is True
    assert bb["node_id"] == "helmet_09"
    assert bb["localized_zone"] == "Deep Face / Zone C"
    assert bb["sample_count"] >= 1
    assert len(bb["timeline"]) >= 1

    # 3. Verify auto-queued EVACUATE_BUZZER and explicit HRI dispatch commands
    pending = client.get(
        "/api/v1/devices/commands/pending",
        headers=dev_headers,
    )
    assert pending.status_code == 200
    cmds = pending.json()
    assert any(c["node_id"] == "helmet_09" and c["command"] == "EVACUATE_BUZZER" for c in cmds)

    ack_disp = client.post(
        "/api/v1/commands/dispatch",
        headers=headers,
        json={
            "node_id": "helmet_09",
            "command": "ACK_SOS_RESCUE_DISPATCHED",
            "params": {"team": "Mine Rescue Alpha"},
        },
    )
    assert ack_disp.status_code in (200, 201), ack_disp.text
    assert ack_disp.json()["command"] == "ACK_SOS_RESCUE_DISPATCHED"

    clear_disp = client.post(
        "/api/v1/commands/dispatch",
        headers=headers,
        json={"node_id": "helmet_09", "command": "SAFE_ALL_CLEAR", "params": {}},
    )
    assert clear_disp.status_code in (200, 201), clear_disp.text
    assert clear_disp.json()["command"] == "SAFE_ALL_CLEAR"


def test_api_validation_uniform_error_payloads_and_metrics_bounds(client):
    """Verify uniform validation/error JSON envelopes and updated real-dataset metrics."""
    token_resp = client.post(
        "/api/v1/auth/login",
        json={"username": "admin", "password": "Admin@1234"},
    )
    assert token_resp.status_code == 200
    headers = {"Authorization": f"Bearer {token_resp.json()['access_token']}"}

    # 1. Out-of-bounds surface-weather coordinates return uniform 422 payload
    bad_lat = client.get("/api/v1/environment/surface-weather?lat=120", headers=headers)
    assert bad_lat.status_code == 422
    lat_body = bad_lat.json()
    assert lat_body["code"] == "VALIDATION_ERROR"
    assert isinstance(lat_body["detail"], list)
    assert isinstance(lat_body["error"], str) and len(lat_body["error"]) > 0

    # 2. Invalid alert_id path parameter (< 1)
    bad_alert = client.post(
        "/api/v1/alerts/0/feedback",
        headers=headers,
        json={"label": "FALSE_ALARM"},
    )
    assert bad_alert.status_code == 422
    alert_body = bad_alert.json()
    assert alert_body["code"] == "VALIDATION_ERROR"

    # 3. Invalid node_id pattern on incident-blackbox query
    bad_node = client.get("/api/v1/ops/incident-blackbox?node_id=bad%20id!", headers=headers)
    assert bad_node.status_code == 422
    assert bad_node.json()["code"] == "VALIDATION_ERROR"

    # 4. Non-existent entity HTTPException preserves structured error envelope
    missing_alert = client.post(
        "/api/v1/alerts/999999/feedback",
        headers=headers,
        json={"label": "FALSE_ALARM"},
    )
    assert missing_alert.status_code == 404
    miss_body = missing_alert.json()
    assert miss_body["code"] == "HTTP_404"
    assert "detail" in miss_body and "error" in miss_body

    # 5. Verify regenerated 6-dataset metrics artifact contains calibrated fields & summary
    metrics_path = ARTIFACTS_DIR / "real_dataset_metrics.json"
    metrics = json.loads(metrics_path.read_text(encoding="utf-8"))
    summary = metrics["summary"]
    assert summary["datasets_evaluated"] == 6
    assert summary["avg_accuracy"] >= 0.85
    assert summary["avg_roc_auc"] >= 0.82
    assert metrics["datasets"]["panel_structural_loading"]["isolation_forest_roc_auc"] >= 0.75



