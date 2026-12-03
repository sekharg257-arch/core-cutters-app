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
