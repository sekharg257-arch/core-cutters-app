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

