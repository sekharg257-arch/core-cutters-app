"""Train and evaluate the supervised RandomForestClassifier for CORE CUTTERS.

Uses scikit-learn RandomForestClassifier when sklearn native extensions are allowed,
and falls back cleanly to the pure-NumPy CART RandomForestClassifier if OS Application
Control blocks sklearn DLL loading. Both backends export an identical portable joblib
tree bundle to backend/app/artifacts/rf_mine_model.joblib.

Usage:
    python scripts/train_rf_model.py
    python scripts/train_rf_model.py --csv path/to/core_cutters_telemetry.csv
"""

from __future__ import annotations

import argparse
import csv
from datetime import datetime, timezone
import json
import math
from pathlib import Path
import sys
from typing import Any

import joblib
import numpy as np

BACKEND_ROOT = Path(__file__).resolve().parents[1]
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))

from app.rf_forest import NumpyRandomForestClassifier, export_sklearn_forest  # noqa: E402

ARTIFACTS_DIR = BACKEND_ROOT / "app" / "artifacts"

RF_FEATURES: tuple[str, ...] = (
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
)

NEUTRAL_DEFAULTS: dict[str, float] = {
    "mq4_adc": 620.0,
    "mq135_adc": 540.0,
    "mq2_adc": 570.0,
    "temp_c": 28.0,
    "humidity_pct": 63.0,
    "piezo_adc": 140.0,
    "hx711_raw": 124500.0,
    "distance_cm": 185.0,
    "accel_mag": 1.0,
    "gyro_mag": 0.25,
}

CLASSES: tuple[str, ...] = ("SAFE", "WARNING", "CRITICAL")


def _safe_float(val: Any, fallback: float) -> float:
    try:
        num = float(val)
        return num if math.isfinite(num) else fallback
    except (TypeError, ValueError):
        return fallback


def _load_real_calibration_priors() -> dict[str, Any]:
    """Read empirical imbalance & noise variance priors learned from real UCI datasets."""
    real_path = ARTIFACTS_DIR / "real_dataset_metrics.json"
    if real_path.is_file():
        try:
            data = json.loads(real_path.read_text(encoding="utf-8"))
            summary = data.get("summary", {})
            return {
                "source": "real_dataset_metrics.json",
                "seismic_imbalance_ratio": float(summary.get("seismic_imbalance_ratio", 14.2)),
                "learned_noise_scale": float(summary.get("learned_noise_scale", 1.0)),
                "datasets_evaluated": int(summary.get("datasets_evaluated", 2)),
            }
        except Exception:
            pass
    return {
        "source": "uci_empirical_defaults",
        "seismic_imbalance_ratio": 14.2,
        "learned_noise_scale": 1.0,
        "datasets_evaluated": 0,
    }


def generate_synthetic_dataset(
    samples_per_class: int = 600,
    seed: int = 42,
    imbalance_ratio: float | None = None,
    noise_scale: float = 1.0,
) -> tuple[np.ndarray, np.ndarray]:
    """Generate 10-channel mine telemetry samples calibrated to real UCI class-imbalance & noise priors."""
    rng = np.random.default_rng(seed)
    X_rows: list[list[float]] = []
    y_rows: list[str] = []

    if imbalance_ratio is not None and imbalance_ratio > 1.5:
        n_safe = int(round(samples_per_class * 1.8))
        n_warning = max(120, int(round(n_safe / max(3.0, imbalance_ratio * 0.35))))
        n_critical = max(80, int(round(n_safe / max(4.5, imbalance_ratio * 0.55))))
    else:
        n_safe = n_warning = n_critical = samples_per_class

    ns = max(0.6, min(1.5, float(noise_scale)))

    for i in range(n_safe):
        if i % 5 == 0:
            mq4 = rng.normal(0.0, 22.0 * ns)
            mq135 = rng.normal(0.0, 20.0 * ns)
            mq2 = rng.normal(0.0, 20.0 * ns)
            hx = rng.normal(0.0, 200.0 * ns)
            dist = rng.normal(0.0, 0.5 * ns)
        else:
            mq4 = rng.normal(620.0, 45.0 * ns)
            mq135 = rng.normal(540.0, 40.0 * ns)
            mq2 = rng.normal(575.0, 40.0 * ns)
            hx = rng.normal(124500.0, 350.0 * ns)
            dist = rng.normal(185.0, 1.0 * ns)
        temp = rng.normal(28.2, 1.5 * ns)
        hum = float(np.clip(rng.normal(63.0, 4.0 * ns), 25.0, 82.0))
        piezo = float(np.clip(rng.normal(140.0, 35.0 * ns), 10.0, 380.0))
        accel = float(np.clip(rng.normal(1.0, 0.03 * ns), 0.85, 1.12))
        gyro = float(np.clip(rng.normal(0.35, 0.4 * ns), 0.0, 3.0))
        X_rows.append([mq4, mq135, mq2, temp, hum, piezo, hx, dist, accel, gyro])
        y_rows.append("SAFE")

    for i in range(n_warning):
        mode = i % 3
        mq4 = rng.normal(620.0, 45.0 * ns)
        mq135 = rng.normal(540.0, 40.0 * ns)
        mq2 = rng.normal(575.0, 40.0 * ns)
        temp = rng.normal(28.5, 1.5 * ns)
        hum = float(np.clip(rng.normal(63.5, 4.0 * ns), 25.0, 84.0))
        piezo = float(np.clip(rng.normal(145.0, 35.0 * ns), 15.0, 400.0))
        hx = rng.normal(124500.0, 350.0 * ns)
        dist = rng.normal(185.0, 1.0 * ns)
        accel = float(np.clip(rng.normal(1.0, 0.03 * ns), 0.88, 1.12))
        gyro = float(np.clip(rng.normal(0.4, 0.4 * ns), 0.0, 3.5))

        if mode == 0:
            mq4 = rng.uniform(1150.0, 1850.0)
            mq2 = rng.uniform(1100.0, 1750.0)
            mq135 = rng.uniform(980.0, 1550.0)
        elif mode == 1:
            piezo = rng.uniform(850.0, 1650.0)
            hx = 124500.0 + rng.uniform(4500.0, 10500.0)
            dist = 185.0 - rng.uniform(4.5, 11.5)
            accel = rng.uniform(1.14, 1.32)
            gyro = rng.uniform(7.0, 20.0)
        else:
            mq2 = rng.uniform(1250.0, 1800.0)
            temp = rng.uniform(36.0, 45.0)

        X_rows.append([mq4, mq135, mq2, temp, hum, piezo, hx, dist, accel, gyro])
        y_rows.append("WARNING")

    for i in range(n_critical):
        mode = i % 3
        mq4 = rng.normal(630.0, 50.0 * ns)
        mq135 = rng.normal(550.0, 45.0 * ns)
        mq2 = rng.normal(580.0, 45.0 * ns)
        temp = rng.normal(29.0, 2.0 * ns)
        hum = float(np.clip(rng.normal(64.0, 5.0 * ns), 20.0, 88.0))
        piezo = float(np.clip(rng.normal(150.0, 40.0 * ns), 20.0, 450.0))
        hx = rng.normal(124500.0, 400.0 * ns)
        dist = rng.normal(185.0, 1.2 * ns)
        accel = float(np.clip(rng.normal(1.0, 0.04 * ns), 0.88, 1.14))
        gyro = float(np.clip(rng.normal(0.5, 0.5 * ns), 0.0, 4.0))

        if mode == 0:
            mq4 = rng.uniform(1950.0, 3400.0)
            mq2 = rng.uniform(1900.0, 3200.0)
            mq135 = rng.uniform(1650.0, 2900.0)
        elif mode == 1:
            piezo = rng.uniform(1850.0, 3400.0)
            hx = 124500.0 + rng.uniform(12000.0, 26000.0)
            dist = 185.0 - rng.uniform(13.0, 30.0)
            accel = rng.uniform(1.36, 2.2)
            gyro = rng.uniform(22.0, 75.0)
        else:
            mq4 = rng.uniform(2200.0, 3300.0)
            mq2 = rng.uniform(2050.0, 3100.0)
            mq135 = rng.uniform(1700.0, 2700.0)
            piezo = rng.uniform(2100.0, 3300.0)
            hx = 124500.0 + rng.uniform(14000.0, 25000.0)
            dist = 185.0 - rng.uniform(15.0, 28.0)
            accel = rng.uniform(1.40, 2.0)
            gyro = rng.uniform(25.0, 65.0)

        X_rows.append([mq4, mq135, mq2, temp, hum, piezo, hx, dist, accel, gyro])
        y_rows.append("CRITICAL")

    return np.asarray(X_rows, dtype=float), np.asarray(y_rows)


def load_csv_dataset(csv_path: Path) -> tuple[np.ndarray, np.ndarray]:
    """Load recorded telemetry CSV export containing risk_level labels."""
    X_rows: list[list[float]] = []
    y_rows: list[str] = []
    with csv_path.open("r", encoding="utf-8", newline="") as f:
        reader = csv.DictReader(f)
        for row in reader:
            label = (row.get("risk_level") or "").strip().upper()
            if label not in CLASSES:
                continue
            vec = [_safe_float(row.get(feat), NEUTRAL_DEFAULTS[feat]) for feat in RF_FEATURES]
            X_rows.append(vec)
            y_rows.append(label)

    if len(X_rows) < 30 or len(set(y_rows)) < 2:
        raise ValueError(
            f"CSV dataset at {csv_path} must contain at least 30 labeled rows across >=2 risk classes."
        )
    return np.asarray(X_rows, dtype=float), np.asarray(y_rows)


def _stratified_split(
    X: np.ndarray,
    y: np.ndarray,
    test_size: float = 0.20,
    seed: int = 42,
) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
    rng = np.random.default_rng(seed)
    train_idx: list[int] = []
    test_idx: list[int] = []
    for cls in np.unique(y):
        cls_idx = np.where(y == cls)[0]
        rng.shuffle(cls_idx)
        n_test = max(1, int(round(len(cls_idx) * test_size)))
        test_idx.extend(cls_idx[:n_test].tolist())
        train_idx.extend(cls_idx[n_test:].tolist())
    return X[train_idx], X[test_idx], y[train_idx], y[test_idx]


def _compute_metrics(
    y_true: np.ndarray,
    y_pred: np.ndarray,
    labels: list[str],
) -> tuple[float, float, float, float, list[list[int]]]:
    acc = float(np.mean(y_true == y_pred))
    label_to_idx = {lbl: i for i, lbl in enumerate(labels)}
    cm = np.zeros((len(labels), len(labels)), dtype=int)
    for yt, yp in zip(y_true, y_pred):
        cm[label_to_idx[str(yt)], label_to_idx[str(yp)]] += 1

    precs: list[float] = []
    recs: list[float] = []
    f1s: list[float] = []
    for i in range(len(labels)):
        tp = float(cm[i, i])
        fp = float(np.sum(cm[:, i]) - tp)
        fn = float(np.sum(cm[i, :]) - tp)
        p = tp / (tp + fp) if (tp + fp) > 0 else 0.0
        r = tp / (tp + fn) if (tp + fn) > 0 else 0.0
        f = (2 * p * r / (p + r)) if (p + r) > 0 else 0.0
        precs.append(p)
        recs.append(r)
        f1s.append(f)

    return acc, float(np.mean(precs)), float(np.mean(recs)), float(np.mean(f1s)), cm.tolist()


def train_and_save(csv_path: Path | None = None) -> dict[str, Any]:
    ARTIFACTS_DIR.mkdir(parents=True, exist_ok=True)
    priors = _load_real_calibration_priors()
    if csv_path is not None:
        X, y = load_csv_dataset(csv_path)
        data_source = f"csv:{csv_path.name}"
    else:
        X, y = generate_synthetic_dataset(
            samples_per_class=600,
            seed=42,
            imbalance_ratio=priors["seismic_imbalance_ratio"],
            noise_scale=priors["learned_noise_scale"],
        )
        data_source = "synthetic_10ch_uci_calibrated_v3"

    X_train, X_test, y_train, y_test = _stratified_split(X, y, test_size=0.20, seed=42)
    present_labels = [c for c in CLASSES if c in set(y)]

    backend_used = "scikit-learn"
    try:
        from sklearn.ensemble import RandomForestClassifier  # type: ignore

        clf = RandomForestClassifier(
            n_estimators=120,
            max_depth=12,
            min_samples_leaf=2,
            class_weight="balanced",
            random_state=42,
            n_jobs=-1,
        )
        clf.fit(X_train, y_train)
        y_pred = clf.predict(X_test)
        trees = export_sklearn_forest(clf)
        classes = [str(c) for c in clf.classes_]
        importances = clf.feature_importances_
    except ImportError as exc:
        print(f"Note: scikit-learn unavailable ({exc}); using pure-NumPy CART RandomForest fallback.")
        backend_used = "numpy_cart_fallback"
        clf = NumpyRandomForestClassifier(
            n_estimators=120,
            max_depth=12,
            min_samples_leaf=2,
            random_state=42,
        )
        clf.fit(X_train, y_train)
        y_pred = clf.predict(X_test)
        trees = clf.trees_
        classes = [str(c) for c in clf.classes_]
        importances = clf.feature_importances_

    acc, prec, rec, f1, cm = _compute_metrics(y_test, y_pred, present_labels)

    bundle = {
        "trees": trees,
        "feature_names": list(RF_FEATURES),
        "classes": classes,
        "neutral_defaults": dict(NEUTRAL_DEFAULTS),
        "model_name": "Hybrid RF + IsolationForest",
        "model_version": "3.0.0",
        "trainer_backend": backend_used,
    }
    model_path = ARTIFACTS_DIR / "rf_mine_model.joblib"
    joblib.dump(bundle, model_path, compress=3)
    edge_pkl_path = ARTIFACTS_DIR / "rf_subsidence_model.pkl"
    joblib.dump(bundle, edge_pkl_path, compress=3)

    uniq, cnts = np.unique(y, return_counts=True)
    class_dist = {str(k): int(v) for k, v in zip(uniq, cnts)}
    metrics = {
        "model_name": "RandomForestClassifier",
        "hybrid_model_name": "Hybrid RF + IsolationForest",
        "model_version": "3.0.0",
        "trainer_backend": backend_used,
        "trained_at": datetime.now(timezone.utc).isoformat(),
        "data_source": data_source,
        "data_provenance": {
            "live_model_training_source": data_source,
            "calibration_priors_from": (
                "UCI Seismic Bumps (Coal Mine) + UCI Gas Sensor Array Drift (MOX)"
                if csv_path is None
                else f"ESP32 CSV ({csv_path.name})"
            ),
            "priors_source_file": priors["source"],
            "uci_seismic_imbalance_ratio": priors["seismic_imbalance_ratio"],
            "learned_noise_scale": priors["learned_noise_scale"],
            "class_distribution": class_dist,
            "strict_simulation_separation": True,
        },
        "total_samples": int(len(y)),
        "train_samples": int(len(y_train)),
        "test_samples": int(len(y_test)),
        "accuracy": round(acc, 4),
        "precision_macro": round(prec, 4),
        "recall_macro": round(rec, 4),
        "f1_macro": round(f1, 4),
        "labels": present_labels,
        "confusion_matrix": cm,
        "feature_importances": {
            feat: round(float(imp), 4)
            for feat, imp in zip(RF_FEATURES, importances)
        },
    }
    metrics_path = ARTIFACTS_DIR / "model_metrics.json"
    metrics_path.write_text(json.dumps(metrics, indent=2), encoding="utf-8")
    return metrics


def main() -> None:
    parser = argparse.ArgumentParser(description="Train CORE CUTTERS RandomForestClassifier artifact.")
    parser.add_argument("--csv", type=Path, default=None, help="Optional telemetry CSV export path to train on.")
    args = parser.parse_args()

    metrics = train_and_save(args.csv)
    print(
        f"Saved RF model v{metrics['model_version']} ({metrics['trainer_backend']}) | "
        f"source={metrics['data_source']} | accuracy={metrics['accuracy']:.4f} | f1_macro={metrics['f1_macro']:.4f}"
    )


if __name__ == "__main__":
    main()
