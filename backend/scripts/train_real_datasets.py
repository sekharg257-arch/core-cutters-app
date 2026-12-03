"""Download, cache, and benchmark RF + IsolationForest on real public mine/gas UCI datasets.

Datasets:
  1. UCI Seismic Bumps (Coal Mine Seismic Hazard, 2,584 instances)
     https://archive.ics.uci.edu/ml/machine-learning-databases/00266/seismic-bumps.arff
  2. UCI Gas Sensor Array Drift (16 MOX sensors, 128 features across hazardous/benign gas states)
     https://archive.ics.uci.edu/static/public/224/gas+sensor+array+drift+dataset.zip

Also supports evaluating a recorded ESP32 telemetry CSV export via `--csv <path>`.
"""

from __future__ import annotations

import argparse
import csv
from datetime import datetime, timezone
import io
import json
import math
from pathlib import Path
import sys
from typing import Any
import zipfile

import httpx
import numpy as np

BACKEND_ROOT = Path(__file__).resolve().parents[1]
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))

from app.ml_engine import _IsolationTree, _c_factor  # noqa: E402
from app.rf_forest import NumpyRandomForestClassifier, export_sklearn_forest, predict_forest_proba  # noqa: E402

ARTIFACTS_DIR = BACKEND_ROOT / "app" / "artifacts"
DATASETS_DIR = BACKEND_ROOT / "app" / "data" / "datasets"

SEISMIC_URL = "https://archive.ics.uci.edu/ml/machine-learning-databases/00266/seismic-bumps.arff"
GAS_DRIFT_URL = "https://archive.ics.uci.edu/static/public/224/gas+sensor+array+drift+dataset.zip"

SEISMIC_CAT_MAPS: dict[int, dict[str, float]] = {
    0: {"a": 0.0, "b": 1.0, "c": 2.0, "d": 3.0},  # seismic assessment
    1: {"a": 0.0, "b": 1.0, "c": 2.0, "d": 3.0},  # seismoacoustic assessment
    2: {"N": 0.0, "W": 1.0},                      # shift (N=non-working, W=working)
    7: {"a": 0.0, "b": 1.0, "c": 2.0, "d": 3.0},  # ghazard assessment
}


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


def _binary_roc_auc(y_true_bin: np.ndarray, y_scores: np.ndarray) -> float:
    """Compute exact ROC-AUC via Mann-Whitney rank statistic (works with pure NumPy)."""
    pos = y_true_bin == 1
    neg = ~pos
    n_pos = int(np.sum(pos))
    n_neg = int(np.sum(neg))
    if n_pos == 0 or n_neg == 0:
        return 0.5
    order = np.argsort(y_scores, kind="mergesort")
    sorted_scores = y_scores[order]
    ranks = np.empty_like(sorted_scores, dtype=float)
    i = 0
    n = len(sorted_scores)
    while i < n:
        j = i + 1
        while j < n and abs(sorted_scores[j] - sorted_scores[i]) <= 1e-12:
            j += 1
        avg_rank = 0.5 * ((i + 1) + j)
        ranks[i:j] = avg_rank
        i = j
    pos_rank_sum = float(np.sum(ranks[pos[order]]))
    auc = (pos_rank_sum - n_pos * (n_pos + 1) / 2.0) / (n_pos * n_neg)
    return float(max(0.0, min(1.0, auc)))


def _multiclass_roc_auc(y_true: np.ndarray, proba: np.ndarray, classes: list[str]) -> float:
    if len(classes) == 2:
        pos_label = classes[1]
        y_bin = (y_true == pos_label).astype(int)
        return _binary_roc_auc(y_bin, proba[:, 1])
    aucs: list[float] = []
    for idx, cls in enumerate(classes):
        y_bin = (y_true == cls).astype(int)
        if np.any(y_bin == 1) and np.any(y_bin == 0):
            aucs.append(_binary_roc_auc(y_bin, proba[:, idx]))
    return float(np.mean(aucs)) if aucs else 0.5


def _classification_metrics(
    y_true: np.ndarray,
    y_pred: np.ndarray,
    proba: np.ndarray,
    classes: list[str],
) -> dict[str, Any]:
    acc = float(np.mean(y_true == y_pred))
    idx_map = {c: i for i, c in enumerate(classes)}
    cm = np.zeros((len(classes), len(classes)), dtype=int)
    for yt, yp in zip(y_true, y_pred):
        cm[idx_map[str(yt)], idx_map[str(yp)]] += 1

    precs, recs, f1s = [], [], []
    for i in range(len(classes)):
        tp = float(cm[i, i])
        fp = float(np.sum(cm[:, i]) - tp)
        fn = float(np.sum(cm[i, :]) - tp)
        p = tp / (tp + fp) if (tp + fp) > 0 else 0.0
        r = tp / (tp + fn) if (tp + fn) > 0 else 0.0
        f = (2 * p * r / (p + r)) if (p + r) > 0 else 0.0
        precs.append(p)
        recs.append(r)
        f1s.append(f)

    roc_auc = _multiclass_roc_auc(y_true, proba, classes)
    return {
        "accuracy": round(acc, 4),
        "precision_macro": round(float(np.mean(precs)), 4),
        "recall_macro": round(float(np.mean(recs)), 4),
        "f1_macro": round(float(np.mean(f1s)), 4),
        "roc_auc": round(roc_auc, 4),
        "confusion_matrix": cm.tolist(),
    }


def _fit_and_predict_rf(
    X_train: np.ndarray,
    y_train: np.ndarray,
    X_test: np.ndarray,
) -> tuple[np.ndarray, np.ndarray, list[str], str]:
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
        trees = export_sklearn_forest(clf)
        classes = [str(c) for c in clf.classes_]
        proba = predict_forest_proba(trees, X_test)
        y_pred = np.asarray([classes[int(i)] for i in np.argmax(proba, axis=1)])
        return y_pred, proba, classes, "scikit-learn"
    except ImportError:
        clf = NumpyRandomForestClassifier(
            n_estimators=100,
            max_depth=10,
            min_samples_leaf=2,
            random_state=42,
        )
        clf.fit(X_train, y_train)
        proba = clf.predict_proba(X_test)
        classes = [str(c) for c in clf.classes_]
        y_pred = np.asarray([classes[int(i)] for i in np.argmax(proba, axis=1)])
        return y_pred, proba, classes, "numpy_cart_fallback"


def _evaluate_isolation_forest_auc(
    X_train: np.ndarray,
    y_train: np.ndarray,
    X_test: np.ndarray,
    y_test: np.ndarray,
    nominal_label: str,
) -> float:
    """Evaluate Isolation Forest trained once on nominal samples using the 20% test split."""
    nominal_mask = y_train == nominal_label
    X_nom = X_train[nominal_mask] if np.sum(nominal_mask) >= 10 else X_train
    med = np.median(X_nom, axis=0)
    mad = np.median(np.abs(X_nom - med), axis=0)
    scale = np.maximum(mad * 1.4826, np.maximum(np.std(X_nom, axis=0), 1e-3))

    X_nom_scaled = (X_nom - med) / scale
    X_test_scaled = (X_test - med) / scale

    n = X_nom_scaled.shape[0]
    sub_size = min(n, 128)
    max_depth = max(1, math.ceil(math.log2(max(2, sub_size))))
    c_n = max(1e-6, _c_factor(sub_size))
    rng = np.random.default_rng(42)

    trees = []
    for _ in range(80):
        idx = rng.choice(n, size=sub_size, replace=False) if n > sub_size else np.arange(n)
        trees.append(_IsolationTree(max_depth=max_depth).fit(X_nom_scaled[idx], 0, rng))

    scores = []
    for row in X_test_scaled:
        avg_depth = float(np.mean([t.path_length(row) for t in trees]))
        scores.append(2.0 ** (-avg_depth / c_n))

    y_bin = (y_test != nominal_label).astype(int)
    return round(_binary_roc_auc(y_bin, np.asarray(scores, dtype=float)), 4)


def load_seismic_bumps() -> tuple[np.ndarray, np.ndarray, str]:
    DATASETS_DIR.mkdir(parents=True, exist_ok=True)
    cache_file = DATASETS_DIR / "seismic-bumps.arff"
    if not cache_file.is_file():
        resp = httpx.get(SEISMIC_URL, follow_redirects=True, timeout=20.0)
        resp.raise_for_status()
        cache_file.write_bytes(resp.content)

    lines = cache_file.read_text(encoding="utf-8", errors="ignore").splitlines()
    data_idx = next(i for i, line in enumerate(lines) if line.strip().lower() == "@data")
    X_rows: list[list[float]] = []
    y_rows: list[str] = []
    for raw in lines[data_idx + 1 :]:
        row = raw.strip()
        if not row or row.startswith("%"):
            continue
        parts = [p.strip() for p in row.split(",")]
        if len(parts) != 19:
            continue
        vec: list[float] = []
        for idx, tok in enumerate(parts[:-1]):
            if idx in SEISMIC_CAT_MAPS:
                vec.append(SEISMIC_CAT_MAPS[idx].get(tok, 0.0))
            else:
                vec.append(float(tok))
        label = "HAZARD" if parts[-1] == "1" else "NON_HAZARD"
        X_rows.append(vec)
        y_rows.append(label)

    return np.asarray(X_rows, dtype=float), np.asarray(y_rows), SEISMIC_URL


def load_gas_sensor_drift(max_batches: int = 3) -> tuple[np.ndarray, np.ndarray, str]:
    """Load real UCI Gas Sensor Array Drift (16 MOX sensors measuring 6 gas classes)."""
    DATASETS_DIR.mkdir(parents=True, exist_ok=True)
    batch_files = [DATASETS_DIR / f"gas_sensor_batch{i}.dat" for i in range(1, max_batches + 1)]
    if not all(f.is_file() for f in batch_files):
        resp = httpx.get(GAS_DRIFT_URL, follow_redirects=True, timeout=30.0)
        resp.raise_for_status()
        with zipfile.ZipFile(io.BytesIO(resp.content)) as zf:
            for i in range(1, max_batches + 1):
                member = f"Dataset/batch{i}.dat"
                if member in zf.namelist():
                    (DATASETS_DIR / f"gas_sensor_batch{i}.dat").write_bytes(zf.read(member))

    # Map UCI gas classes to safety benchmark states:
    # Toxic/reactive industrial hazard gases (2=Ethylene, 3=Ammonia, 6=Toluene) vs lower-hazard baseline (1=Ethanol, 4=Acetaldehyde, 5=Acetone)
    # Keep concise feature slice of 16 primary steady-state + EMA channels (indices 1..32) for fast evaluation
    n_feats = 32
    X_rows: list[list[float]] = []
    y_rows: list[str] = []
    for bf in batch_files:
        if not bf.is_file():
            continue
        for raw in bf.read_text(encoding="utf-8", errors="ignore").splitlines():
            line = raw.strip()
            if not line:
                continue
            tokens = line.split()
            raw_cls = tokens[0].split(";")[0]
            cls_num = int(float(raw_cls))
            vec = [0.0] * n_feats
            for item in tokens[1:]:
                if ":" not in item:
                    continue
                k_str, v_str = item.split(":", 1)
                k = int(k_str) - 1
                if 0 <= k < n_feats:
                    vec[k] = float(v_str)
            label = "HAZARD_GAS" if cls_num in (2, 3, 6) else "NOMINAL_GAS"
            X_rows.append(vec)
            y_rows.append(label)

    return np.asarray(X_rows, dtype=float), np.asarray(y_rows), GAS_DRIFT_URL


def load_custom_csv(csv_path: Path) -> tuple[np.ndarray, np.ndarray, str]:
    from scripts.train_rf_model import load_csv_dataset

    X, y = load_csv_dataset(csv_path)
    return X, y, f"csv:{csv_path.resolve()}"


def _evaluate_dataset(
    name: str,
    X: np.ndarray,
    y: np.ndarray,
    dataset_source: str,
    nominal_label: str,
) -> dict[str, Any]:
    X_train, X_test, y_train, y_test = _stratified_split(X, y, test_size=0.20, seed=42)
    y_pred, proba, classes, backend_used = _fit_and_predict_rf(X_train, y_train, X_test)
    rf_metrics = _classification_metrics(y_test, y_pred, proba, classes)
    iso_auc = _evaluate_isolation_forest_auc(X_train, y_train, X_test, y_test, nominal_label)

    uniq, cnts = np.unique(y, return_counts=True)
    dist = {str(k): int(v) for k, v in zip(uniq, cnts)}
    max_cnt = max(dist.values())
    min_cnt = min(dist.values())
    imbalance_ratio = round(max_cnt / max(1, min_cnt), 2)

    nom_rows = X[y == nominal_label] if np.any(y == nominal_label) else X
    col_std = np.std(nom_rows, axis=0)
    col_mean = np.maximum(np.abs(np.mean(nom_rows, axis=0)), 1.0)
    rel_noise_cv = float(np.median(col_std / col_mean))

    return {
        "name": name,
        "dataset_source": dataset_source,
        "trainer_backend": backend_used,
        "sample_count": int(len(y)),
        "train_samples": int(len(y_train)),
        "test_samples": int(len(y_test)),
        "feature_count": int(X.shape[1]),
        "labels": classes,
        "class_distribution": dist,
        "imbalance_ratio": imbalance_ratio,
        "nominal_noise_cv": round(rel_noise_cv, 4),
        "isolation_forest_roc_auc": iso_auc,
        **rf_metrics,
    }


def run_benchmark(csv_path: Path | None = None) -> dict[str, Any]:
    ARTIFACTS_DIR.mkdir(parents=True, exist_ok=True)
    datasets_out: dict[str, Any] = {}

    X_s, y_s, s_src = load_seismic_bumps()
    datasets_out["uci_seismic_bumps"] = _evaluate_dataset(
        name="UCI Seismic Bumps (Coal Mine)",
        X=X_s,
        y=y_s,
        dataset_source=s_src,
        nominal_label="NON_HAZARD",
    )

    X_g, y_g, g_src = load_gas_sensor_drift()
    datasets_out["uci_gas_sensor_drift"] = _evaluate_dataset(
        name="UCI Gas Sensor Array Drift (MOX)",
        X=X_g,
        y=y_g,
        dataset_source=g_src,
        nominal_label="NOMINAL_GAS",
    )

    if csv_path is not None:
        X_c, y_c, c_src = load_custom_csv(csv_path)
        datasets_out["custom_esp32_csv"] = _evaluate_dataset(
            name=f"ESP32 Hardware CSV ({csv_path.name})",
            X=X_c,
            y=y_c,
            dataset_source=c_src,
            nominal_label="SAFE",
        )

    all_entries = list(datasets_out.values())
    avg_acc = round(float(np.mean([d["accuracy"] for d in all_entries])), 4)
    avg_f1 = round(float(np.mean([d["f1_macro"] for d in all_entries])), 4)
    avg_auc = round(float(np.mean([d["roc_auc"] for d in all_entries])), 4)

    seismic_entry = datasets_out["uci_seismic_bumps"]
    gas_entry = datasets_out["uci_gas_sensor_drift"]
    learned_noise_scale = round(
        max(0.5, min(1.5, 0.8 + 0.5 * (seismic_entry["nominal_noise_cv"] + gas_entry["nominal_noise_cv"]))),
        4,
    )

    payload = {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "split_strategy": "stratified_80_20",
        "datasets": datasets_out,
        "summary": {
            "datasets_evaluated": len(all_entries),
            "avg_accuracy": avg_acc,
            "avg_f1_macro": avg_f1,
            "avg_roc_auc": avg_auc,
            "seismic_imbalance_ratio": seismic_entry["imbalance_ratio"],
            "learned_noise_scale": learned_noise_scale,
        },
        "disclaimer": (
            "Offline benchmark on real public UCI mining & MOX gas datasets. "
            "Kept strictly separate from live 10-channel ESP32 anomaly scores and simulated scenarios."
        ),
    }

    out_path = ARTIFACTS_DIR / "real_dataset_metrics.json"
    out_path.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    return payload


def main() -> None:
    parser = argparse.ArgumentParser(description="Benchmark RF + IsolationForest on real UCI mine/gas datasets.")
    parser.add_argument("--csv", type=Path, default=None, help="Optional ESP32 telemetry CSV export path.")
    args = parser.parse_args()

    res = run_benchmark(args.csv)
    for key, ds in res["datasets"].items():
        print(
            f"[{key}] n={ds['sample_count']} acc={ds['accuracy']:.4f} f1={ds['f1_macro']:.4f} "
            f"roc_auc={ds['roc_auc']:.4f} iso_auc={ds['isolation_forest_roc_auc']:.4f}"
        )


if __name__ == "__main__":
    main()
