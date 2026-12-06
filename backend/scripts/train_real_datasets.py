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

from app.dataset_audit import (  # noqa: E402
    KEE_DATA_DIR,
    build_dataset_audit_report,
    fit_fold_imputer,
    load_data_large_stream,
    load_methane_stream,
    load_panels_xlsx,
    load_vibration_windows,
    transform_with_imputer,
)
from app.ml_engine import _IsolationTree, _c_factor  # noqa: E402
from app.rf_forest import (  # noqa: E402
    NumpyExtraTreesClassifier,
    NumpyGradientBoostingClassifier,
    NumpyRandomForestClassifier,
    export_sklearn_forest,
    predict_forest_proba,
)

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


def _binary_pr_auc(y_true_bin: np.ndarray, y_scores: np.ndarray) -> float:
    """Compute Average Precision / PR-AUC safely without external dependencies."""
    y_bin = np.asarray(y_true_bin, dtype=np.int64)
    if np.sum(y_bin) == 0:
        return 0.0
    order = np.argsort(-np.asarray(y_scores, dtype=np.float64), kind="mergesort")
    y_sorted = y_bin[order]
    tp = np.cumsum(y_sorted)
    ranks = np.arange(1, len(y_sorted) + 1, dtype=np.float64)
    precisions = tp / ranks
    return float(np.sum(precisions[y_sorted == 1]) / np.sum(y_bin))


def _stratified_train_val_test_split(
    X: np.ndarray,
    y: np.ndarray,
    train_frac: float = 0.60,
    val_frac: float = 0.20,
    seed: int = 42,
) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Return stratified non-overlapping train, val, and test index arrays."""
    rng = np.random.default_rng(seed)
    tr_idx, va_idx, te_idx = [], [], []
    for cls in np.unique(y):
        cls_idx = np.where(y == cls)[0]
        rng.shuffle(cls_idx)
        n_c = len(cls_idx)
        n_tr = max(1, int(round(n_c * train_frac)))
        n_va = max(1, int(round(n_c * val_frac)))
        if n_tr + n_va >= n_c:
            n_va = max(1, (n_c - n_tr) // 2)
        tr_idx.extend(cls_idx[:n_tr].tolist())
        va_idx.extend(cls_idx[n_tr : n_tr + n_va].tolist())
        te_idx.extend(cls_idx[n_tr + n_va :].tolist())
    return (
        np.asarray(tr_idx, dtype=np.int64),
        np.asarray(va_idx, dtype=np.int64),
        np.asarray(te_idx, dtype=np.int64),
    )


def _positive_class(classes: list[str], nominal_label: str) -> str:
    if len(classes) != 2:
        return classes[-1]
    return classes[1] if classes[0] == str(nominal_label) else classes[0]


def _tune_threshold_on_val(
    y_val: np.ndarray,
    proba_val: np.ndarray,
    classes: list[str],
    nominal_label: str,
) -> tuple[float, float]:
    """Select optimal probability threshold strictly on the validation fold."""
    if len(classes) != 2:
        return 0.50, 0.0
    pos_cls = _positive_class(classes, nominal_label)
    pos_idx = classes.index(pos_cls)
    neg_cls = classes[1 - pos_idx]
    pos_scores = proba_val[:, pos_idx]

    best_thr = 0.50
    best_f1 = -1.0
    idx_map = {c: i for i, c in enumerate(classes)}
    for thr in np.linspace(0.15, 0.92, 32):
        preds = np.where(pos_scores >= thr, pos_cls, neg_cls)
        cm = np.zeros((2, 2), dtype=int)
        for yt, yp in zip(y_val, preds):
            cm[idx_map[str(yt)], idx_map[str(yp)]] += 1
        f1s = []
        for i in range(2):
            tp = float(cm[i, i])
            fp = float(np.sum(cm[:, i]) - tp)
            fn = float(np.sum(cm[i, :]) - tp)
            p = tp / (tp + fp) if (tp + fp) > 0 else 0.0
            r = tp / (tp + fn) if (tp + fn) > 0 else 0.0
            f1s.append((2 * p * r / (p + r)) if (p + r) > 0 else 0.0)
        macro_f1 = float(np.mean(f1s))
        if macro_f1 > best_f1:
            best_f1 = macro_f1
            best_thr = float(thr)
    return round(best_thr, 3), round(best_f1, 4)


def _classification_metrics(
    y_true: np.ndarray,
    y_pred: np.ndarray,
    proba: np.ndarray,
    classes: list[str],
    *,
    val_threshold: float | None = None,
    nominal_label: str = "NON_HAZARD",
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
    out: dict[str, Any] = {
        "accuracy": round(acc, 4),
        "precision_macro": round(float(np.mean(precs)), 4),
        "recall_macro": round(float(np.mean(recs)), 4),
        "f1_macro": round(float(np.mean(f1s)), 4),
        "roc_auc": round(roc_auc, 4),
        "confusion_matrix": cm.tolist(),
    }
    if len(classes) == 2:
        pos_cls = _positive_class(classes, nominal_label)
        pos_idx = classes.index(pos_cls)
        neg_cls = classes[1 - pos_idx]
        pos_scores = proba[:, pos_idx]
        y_bin = (y_true == pos_cls).astype(np.int64)
        out["pr_auc"] = round(_binary_pr_auc(y_bin, pos_scores), 4)

        thr = 0.50 if val_threshold is None else float(val_threshold)
        preds_thr = np.where(pos_scores >= thr, pos_cls, neg_cls)
        cm_t = np.zeros((2, 2), dtype=int)
        for yt, yp in zip(y_true, preds_thr):
            cm_t[idx_map[str(yt)], idx_map[str(yp)]] += 1
        f1_t = []
        for i in range(2):
            tp_t = float(cm_t[i, i])
            fp_t = float(np.sum(cm_t[:, i]) - tp_t)
            fn_t = float(np.sum(cm_t[i, :]) - tp_t)
            p_t = tp_t / (tp_t + fp_t) if (tp_t + fp_t) > 0 else 0.0
            r_t = tp_t / (tp_t + fn_t) if (tp_t + fn_t) > 0 else 0.0
            f1_t.append((2 * p_t * r_t / (p_t + r_t)) if (p_t + r_t) > 0 else 0.0)
        out["optimal_threshold"] = round(thr, 3)
        out["calibrated_f1_macro"] = round(float(np.mean(f1_t)), 4)
        out["calibrated_accuracy"] = round(float(np.mean(y_true == preds_thr)), 4)
    return out


def _fit_model_family(
    model_kind: str,
    X_train: np.ndarray,
    y_train: np.ndarray,
    X_val: np.ndarray,
    X_test: np.ndarray,
) -> tuple[np.ndarray, np.ndarray, np.ndarray, list[str], str]:
    """Train a classifier family and return validation + test probabilities."""
    # Subsample fit set safely if large (>3500 rows) while preserving minority class samples
    if len(y_train) > 3500:
        rng = np.random.default_rng(42)
        uniq, counts = np.unique(y_train, return_counts=True)
        min_cls = uniq[int(np.argmin(counts))]
        min_idx = np.where(y_train == min_cls)[0]
        other_idx = np.where(y_train != min_cls)[0]
        cap = max(1000, 3500 - len(min_idx))
        if len(other_idx) > cap:
            other_idx = rng.choice(other_idx, size=cap, replace=False)
        fit_idx = np.sort(np.concatenate([min_idx, other_idx]))
        X_fit, y_fit = X_train[fit_idx], y_train[fit_idx]
    else:
        X_fit, y_fit = X_train, y_train

    if model_kind == "random_forest":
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
            clf.fit(X_fit, y_fit)
            trees = export_sklearn_forest(clf)
            classes = [str(c) for c in clf.classes_]
            proba_val = predict_forest_proba(trees, X_val)
            proba_test = predict_forest_proba(trees, X_test)
            y_pred_test = np.asarray([classes[int(i)] for i in np.argmax(proba_test, axis=1)])
            return proba_val, proba_test, y_pred_test, classes, "scikit-learn"
        except (ImportError, OSError):
            clf = NumpyRandomForestClassifier(
                n_estimators=60,
                max_depth=10,
                min_samples_leaf=2,
                class_weight_power=0.70,
                random_state=42,
            )
            clf.fit(X_fit, y_fit)
            classes = [str(c) for c in clf.classes_]
            proba_val = clf.predict_proba(X_val)
            proba_test = clf.predict_proba(X_test)
            y_pred_test = np.asarray([classes[int(i)] for i in np.argmax(proba_test, axis=1)])
            return proba_val, proba_test, y_pred_test, classes, "numpy_rf"

    if model_kind == "extra_trees":
        clf = NumpyExtraTreesClassifier(
            n_estimators=60,
            max_depth=10,
            min_samples_leaf=2,
            class_weight_power=0.70,
            random_state=43,
        )
        clf.fit(X_fit, y_fit)
        classes = [str(c) for c in clf.classes_]
        proba_val = clf.predict_proba(X_val)
        proba_test = clf.predict_proba(X_test)
        y_pred_test = np.asarray([classes[int(i)] for i in np.argmax(proba_test, axis=1)])
        return proba_val, proba_test, y_pred_test, classes, "numpy_extra_trees"

    if model_kind == "gradient_boosting":
        clf = NumpyGradientBoostingClassifier(
            n_estimators=42,
            learning_rate=0.10,
            max_depth=4,
            min_samples_leaf=5,
            class_weight_power=0.55,
            random_state=44,
        )
        clf.fit(X_fit, y_fit)
        classes = [str(c) for c in clf.classes_]
        proba_val = clf.predict_proba(X_val)
        proba_test = clf.predict_proba(X_test)
        y_pred_test = np.asarray([classes[int(i)] for i in np.argmax(proba_test, axis=1)])
        return proba_val, proba_test, y_pred_test, classes, "numpy_gbdt"

    raise ValueError(f"Unsupported model_kind={model_kind}")


def _fit_and_predict_rf(
    X_train: np.ndarray,
    y_train: np.ndarray,
    X_test: np.ndarray,
) -> tuple[np.ndarray, np.ndarray, list[str], str]:
    _, proba_test, y_pred_test, classes, backend = _fit_model_family(
        "random_forest", X_train, y_train, X_test, X_test
    )
    return y_pred_test, proba_test, classes, backend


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
    for _ in range(45):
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
        # Causal domain ratios: seismic energy/bump, seismoacoustic interaction, multi-band bumps
        nbumps_total = float(vec[8])
        energy_tot = float(vec[16])
        max_energy = float(vec[17])
        energy_per_bump = energy_tot / max(1.0, nbumps_total)
        high_band_bumps = float(vec[11]) + float(vec[12]) + float(vec[13])
        seismo_hazard_prod = (float(vec[0]) + 1.0) * (float(vec[1]) + 1.0) * (float(vec[7]) + 1.0)
        energy_concentration = max_energy / max(1.0, energy_tot)
        vec.extend([energy_per_bump, high_band_bumps, seismo_hazard_prod, energy_concentration])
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


def _evaluate_split_portfolio(
    *,
    name: str,
    X: np.ndarray,
    y: np.ndarray,
    train_idx: np.ndarray,
    val_idx: np.ndarray,
    test_idx: np.ndarray,
    dataset_source: str,
    nominal_label: str,
    split_strategy: str,
    extra_meta: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Train and compare RF, ExtraTrees, and GBDT using zero-leakage train-only preprocessing."""
    y_str = np.asarray([str(v) for v in y])

    # Fit imputer strictly on train indices before transforming val/test
    imputer = fit_fold_imputer(X[train_idx])
    X_train = transform_with_imputer(X[train_idx], imputer)
    X_val = transform_with_imputer(X[val_idx], imputer)
    X_test = transform_with_imputer(X[test_idx], imputer)
    y_train, y_val, y_test = y_str[train_idx], y_str[val_idx], y_str[test_idx]

    model_families = ["random_forest", "extra_trees", "gradient_boosting"]
    candidates: dict[str, dict[str, Any]] = {}
    best_kind = "random_forest"
    best_score = (-1.0, -1.0)
    best_artifacts: dict[str, Any] = {}

    for kind in model_families:
        proba_val, proba_test, y_pred_test, classes, backend_used = _fit_model_family(
            kind, X_train, y_train, X_val, X_test
        )
        y_pred_val = np.asarray([classes[int(i)] for i in np.argmax(proba_val, axis=1)])
        val_thr, val_cal_f1 = _tune_threshold_on_val(y_val, proba_val, classes, nominal_label)
        val_metrics = _classification_metrics(
            y_val,
            y_pred_val,
            proba_val,
            classes,
            val_threshold=val_thr,
            nominal_label=nominal_label,
        )
        test_metrics = _classification_metrics(
            y_test,
            y_pred_test,
            proba_test,
            classes,
            val_threshold=val_thr,
            nominal_label=nominal_label,
        )
        candidates[kind] = {
            "trainer_backend": backend_used,
            "val_f1_macro": val_metrics.get("calibrated_f1_macro", val_metrics["f1_macro"]),
            "val_roc_auc": val_metrics["roc_auc"],
            "test_accuracy": test_metrics["accuracy"],
            "test_f1_macro": test_metrics["f1_macro"],
            "test_calibrated_f1_macro": test_metrics.get("calibrated_f1_macro", test_metrics["f1_macro"]),
            "test_roc_auc": test_metrics["roc_auc"],
            "test_pr_auc": test_metrics.get("pr_auc"),
            "val_optimal_threshold": val_thr,
        }
        rank_tuple = (
            float(candidates[kind]["val_f1_macro"]),
            float(candidates[kind]["val_roc_auc"]),
        )
        if rank_tuple > best_score:
            best_score = rank_tuple
            best_kind = kind
            best_artifacts = {
                "backend_used": backend_used,
                "classes": classes,
                "metrics": test_metrics,
            }

    iso_auc = _evaluate_isolation_forest_auc(X_train, y_train, X_test, y_test, nominal_label)

    uniq, cnts = np.unique(y_str, return_counts=True)
    dist = {str(k): int(v) for k, v in zip(uniq, cnts)}
    max_cnt = max(dist.values())
    min_cnt = min(dist.values())
    imbalance_ratio = round(max_cnt / max(1, min_cnt), 2)

    nom_mask = y_train == str(nominal_label)
    nom_rows = X_train[nom_mask] if np.any(nom_mask) else X_train
    col_std = np.nanstd(nom_rows, axis=0)
    col_mean = np.maximum(np.abs(np.nanmean(nom_rows, axis=0)), 1.0)
    rel_noise_cv = float(np.nanmedian(col_std / col_mean))

    out: dict[str, Any] = {
        "name": name,
        "dataset_source": dataset_source,
        "trainer_backend": best_artifacts["backend_used"],
        "selected_model": best_kind,
        "leak_free_split_strategy": split_strategy,
        "sample_count": int(len(y_str)),
        "train_samples": int(len(y_train)),
        "val_samples": int(len(y_val)),
        "test_samples": int(len(y_test)),
        "feature_count": int(X_train.shape[1]),
        "labels": best_artifacts["classes"],
        "class_distribution": dist,
        "imbalance_ratio": imbalance_ratio,
        "nominal_noise_cv": round(rel_noise_cv, 4),
        "isolation_forest_roc_auc": iso_auc,
        "model_comparison": candidates,
        **best_artifacts["metrics"],
    }
    if extra_meta:
        out.update(extra_meta)
    return out


def _evaluate_dataset(
    name: str,
    X: np.ndarray,
    y: np.ndarray,
    dataset_source: str,
    nominal_label: str,
) -> dict[str, Any]:
    tr_idx, va_idx, te_idx = _stratified_train_val_test_split(X, y, train_frac=0.60, val_frac=0.20, seed=42)
    return _evaluate_split_portfolio(
        name=name,
        X=X,
        y=y,
        train_idx=tr_idx,
        val_idx=va_idx,
        test_idx=te_idx,
        dataset_source=dataset_source,
        nominal_label=nominal_label,
        split_strategy="stratified_60_20_20",
    )


def _bin_to_labels(y: np.ndarray, neg: str = "NOMINAL", pos: str = "HAZARD") -> np.ndarray:
    return np.asarray([pos if int(v) == 1 else neg for v in y])


def run_benchmark(csv_path: Path | None = None) -> dict[str, Any]:
    ARTIFACTS_DIR.mkdir(parents=True, exist_ok=True)
    audit_report = build_dataset_audit_report(KEE_DATA_DIR, ARTIFACTS_DIR / "dataset_audit_report.json")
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

    if KEE_DATA_DIR.exists():
        # 1. Polish Coal Mine Methane & Ventilation (streamed chronological split)
        if (KEE_DATA_DIR / "methane_data" / "methane_data.csv").is_file():
            m = load_methane_stream(KEE_DATA_DIR, stride=500, max_rows=20000)
            datasets_out["polish_coal_mine_methane"] = _evaluate_split_portfolio(
                name="Polish Coal Mine Methane & Ventilation (Multi-Sensor)",
                X=m["X"],
                y=_bin_to_labels(m["y"], "NOMINAL_CH4", "HAZARD_CH4"),
                train_idx=m["train_idx"],
                val_idx=m["val_idx"],
                test_idx=m["test_idx"],
                dataset_source="local:data_sets_kee/methane_data/methane_data.csv",
                nominal_label="NOMINAL_CH4",
                split_strategy=m["split_strategy"],
                extra_meta={
                    "excluded_target_columns": m["excluded_target_columns"],
                    "raw_rows_scanned": m["total_rows_scanned"],
                    "stream_stride": m["stride"],
                },
            )

        # 2. Structural Rock-Mechanics Panels B1..3, C1..2, Solid4 (panel-grouped holdout)
        if (KEE_DATA_DIR / "B_Panel_1.xlsx").is_file():
            p = load_panels_xlsx(KEE_DATA_DIR, stride=10)
            datasets_out["panel_structural_loading"] = _evaluate_split_portfolio(
                name="Longwall & Solid Structural Panels (Load -> Convergence)",
                X=p["X"],
                y=_bin_to_labels(p["y"], "NOMINAL_LOAD", "HIGH_CONVERGENCE"),
                train_idx=p["train_idx"],
                val_idx=p["val_idx"],
                test_idx=p["test_idx"],
                dataset_source="local:data_sets_kee/B_Panel_1..3+C_Panel_1..2+Solid_Panel_4.xlsx",
                nominal_label="NOMINAL_LOAD",
                split_strategy=p["split_strategy"],
                extra_meta={
                    "train_panels": p["train_panels"],
                    "val_panels": p["val_panels"],
                    "test_panels": p["test_panels"],
                    "excluded_target_columns": p["excluded_target_columns"],
                },
            )

        # 3. Environmental Barometric & Thermal Telemetry (DATA-large.CSV chronological forecast)
        if (KEE_DATA_DIR / "DATA-large.CSV").is_file():
            e = load_data_large_stream(KEE_DATA_DIR, stride=30)
            datasets_out["environmental_telemetry_drift"] = _evaluate_split_portfolio(
                name="Environmental Barometric & Thermal Drift Forecast",
                X=e["X"],
                y=_bin_to_labels(e["y"], "STABLE_ENV", "ENV_EXCURSION"),
                train_idx=e["train_idx"],
                val_idx=e["val_idx"],
                test_idx=e["test_idx"],
                dataset_source="local:data_sets_kee/DATA-large.CSV",
                nominal_label="STABLE_ENV",
                split_strategy=e["split_strategy"],
                extra_meta={
                    "raw_rows_scanned": e["total_rows_scanned"],
                    "stream_stride": e["stride"],
                },
            )

        # 4. Structural Micro-Vibration Waveform Windows (vibrations.csv non-leaky forecast)
        if (KEE_DATA_DIR / "vibrations.csv").is_file():
            v = load_vibration_windows(KEE_DATA_DIR, window_size=64, step=32)
            datasets_out["structural_vibration_windows"] = _evaluate_split_portfolio(
                name="Structural Micro-Vibration Next-Window Excitation",
                X=v["X"],
                y=_bin_to_labels(v["y"], "NOMINAL_VIB", "HIGH_EXCITATION"),
                train_idx=v["train_idx"],
                val_idx=v["val_idx"],
                test_idx=v["test_idx"],
                dataset_source="local:data_sets_kee/vibrations.csv",
                nominal_label="NOMINAL_VIB",
                split_strategy=v["split_strategy"],
                extra_meta={
                    "raw_samples": v["raw_samples"],
                    "window_size": v["window_size"],
                },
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
        "leak_free_audit": {
            "threshold_tuning_fold": "validation_fold_only",
            "imputation_fit_fold": "train_fold_only",
            "excluded_non_telemetry_count": len(audit_report["excluded_files"]),
            "models_compared": ["random_forest", "extra_trees", "gradient_boosting", "isolation_forest"],
        },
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
            "Offline benchmark on real public UCI mining/gas datasets and local mine telemetry "
            "archives. Macro regional tables are excluded, and real-dataset metrics remain strictly "
            "separate from live 10-channel ESP32 anomaly scores and simulated scenarios."
        ),
    }

    out_path = ARTIFACTS_DIR / "real_dataset_metrics.json"
    out_path.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    return payload


def main() -> None:
    parser = argparse.ArgumentParser(description="Benchmark RF/ExtraTrees/GBDT + IsolationForest on real datasets.")
    parser.add_argument("--csv", type=Path, default=None, help="Optional ESP32 telemetry CSV export path.")
    args = parser.parse_args()

    res = run_benchmark(args.csv)
    for key, ds in res["datasets"].items():
        print(
            f"[{key}] n={ds['sample_count']} best={ds['selected_model']} acc={ds['accuracy']:.4f} "
            f"f1={ds['f1_macro']:.4f} cal_f1={ds.get('calibrated_f1_macro', ds['f1_macro']):.4f} "
            f"roc_auc={ds['roc_auc']:.4f} iso_auc={ds['isolation_forest_roc_auc']:.4f}"
        )


if __name__ == "__main__":
    main()
