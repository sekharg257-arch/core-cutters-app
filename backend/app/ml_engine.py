"""Hybrid ML anomaly engine: signal denoising, supervised Random Forest + IsolationForest/PCA/Z."""

from datetime import datetime, timezone
from functools import lru_cache
import json
import logging
import math
from pathlib import Path
from typing import Any

import joblib
import numpy as np

from .forecaster import _linear_slope, analyze_piezo_fft
from .rf_forest import predict_forest_proba

logger = logging.getLogger("core_cutters.ml")

MIN_BASELINE_SAMPLES = 10
MODEL_NAME = "Hybrid RF + IsolationForest"
MODEL_VERSION = "3.0.0"
DISCLAIMER = "Early-warning anomaly indicator only; does not predict exact mine-collapse timing."
ARTIFACTS_DIR = Path(__file__).resolve().parent / "artifacts"
CLEAN_ARTIFACTS_DIR = ARTIFACTS_DIR / "core_cutters_clean"
RUNTIME_RF_FEATURES: tuple[str, ...] = (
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
_LEGACY_PANEL_LEAK_PREFIXES: tuple[str, ...] = ("SP", "SG", "LVTD", "PS", "Live Airbag")

DEFAULT_SAMPLE_INTERVAL_MINUTES = 2.5 / 60.0
PRECURSOR_SHORT_HORIZON_MINUTES = 5.0
PRECURSOR_LONG_HORIZON_MINUTES = 15.0

# Configurable early-recall sensitivity and precursor calibration knobs.
EARLY_RECALL_CONFIG: dict[str, float] = {
    "sensitivity_multiplier": 1.0,
    "warning_score_boost_max": 28.0,
    "precursor_warning_urgency": 0.58,
    "precursor_critical_urgency": 0.92,
    "multi_domain_drift_z": 2.4,
    "warning_threshold_scale": 0.90,
}

# Precursor channel specs: (hazard_direction, min_rate_per_min, min_net_shift, hard_critical_cutoff, pinned_fault_guard)
# direction = +1 means rising values increase hazard; -1 means falling values increase hazard (roof sag).
_PRECURSOR_CHANNEL_SPECS: dict[str, tuple[float, float, float, float, bool]] = {
    "mq4_adc": (1.0, 14.0, 55.0, 2400.0, True),
    "mq2_adc": (1.0, 14.0, 50.0, 2200.0, True),
    "mq135_adc": (1.0, 12.0, 50.0, 1900.0, True),
    "ch4_ppm": (1.0, 25.0, 120.0, 5000.0, False),
    "co_ppm": (1.0, 2.0, 8.0, 50.0, False),
    "h2s_ppm": (1.0, 0.5, 2.0, 15.0, False),
    "distance_cm": (-1.0, 0.25, 2.2, 155.0, True),
    "displacement_mm": (1.0, 1.5, 12.0, 250.0, False),
    "hx711_raw": (1.0, 220.0, 1400.0, 165000.0, False),
    "strain_hx711": (1.0, 220.0, 1400.0, 165000.0, False),
    "piezo_adc": (1.0, 16.0, 55.0, 2200.0, True),
    "piezo_vibration": (1.0, 16.0, 55.0, 2200.0, True),
    "tilt_deg": (1.0, 0.5, 3.0, 25.0, False),
    "accel_mag": (1.0, 0.02, 0.06, 0.45, False),
    "gyro_mag": (1.0, 0.75, 2.5, 25.0, False),
    "heart_rate_bpm": (1.0, 2.0, 12.0, 145.0, True),
    "spo2_pct": (-1.0, 0.25, 2.0, 90.0, True),
    "body_temp_c": (1.0, 0.1, 0.8, 39.5, True),
}


@lru_cache(maxsize=1)
def _load_rf_bundle() -> dict[str, Any] | None:
    model_path = ARTIFACTS_DIR / "rf_mine_model.joblib"
    if not model_path.is_file():
        logger.warning(
            "Supervised RF bundle missing at %s; falling back to unsupervised IsolationForest/PCA/Z-score scoring.",
            model_path,
        )
        return None
    try:
        return joblib.load(model_path)
    except Exception as exc:
        logger.warning("Failed to load RF bundle %s (%s); using unsupervised fallback.", model_path, type(exc).__name__)
        return None


@lru_cache(maxsize=1)
def get_model_metrics() -> dict[str, Any]:
    metrics_path = ARTIFACTS_DIR / "model_metrics.json"
    if not metrics_path.is_file():
        return {}
    try:
        return json.loads(metrics_path.read_text(encoding="utf-8"))
    except Exception:
        return {}


@lru_cache(maxsize=1)
def get_real_dataset_metrics() -> dict[str, Any]:
    metrics_path = ARTIFACTS_DIR / "real_dataset_metrics.json"
    if not metrics_path.is_file():
        return {}
    try:
        return json.loads(metrics_path.read_text(encoding="utf-8"))
    except Exception:
        return {}


@lru_cache(maxsize=1)
def get_dataset_audit_report() -> dict[str, Any]:
    audit_path = ARTIFACTS_DIR / "dataset_audit_report.json"
    if not audit_path.is_file():
        return {}
    try:
        return json.loads(audit_path.read_text(encoding="utf-8"))
    except Exception:
        return {}


def _safe_read_json(path: Path, default: Any) -> Any:
    if not path.is_file():
        return default
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return default


def get_clean_models_status() -> dict[str, Any]:
    """Inspect optional clean/GPU manifests & gitignored artifacts with deterministic fallbacks."""
    clean_dir = CLEAN_ARTIFACTS_DIR
    manifest_path = clean_dir / "clean_models_manifest.json"
    gpu_path = clean_dir / "gpu_metrics.json"
    noleak_metrics_path = clean_dir / "structural_convergence_noleak_metrics.json"

    manifest = _safe_read_json(manifest_path, {})
    gpu_entries = _safe_read_json(gpu_path, [])
    noleak_metrics = _safe_read_json(noleak_metrics_path, {})

    runtime_bundle = _load_rf_bundle()
    runtime_features = list(runtime_bundle.get("feature_names", RUNTIME_RF_FEATURES)) if runtime_bundle else list(RUNTIME_RF_FEATURES)

    models_status: dict[str, dict[str, Any]] = {}
    available_count = 0
    missing_count = 0

    if isinstance(manifest, dict):
        for artifact_name, meta in manifest.items():
            if not isinstance(meta, dict):
                continue
            artifact_path = clean_dir / artifact_name
            exists = artifact_path.is_file()
            if exists:
                available_count += 1
            else:
                missing_count += 1

            feats = meta.get("features") if isinstance(meta.get("features"), list) else []
            has_panel_leak_cols = any(
                str(f).startswith(_LEGACY_PANEL_LEAK_PREFIXES) or str(f) == "Total Moment (kip ft)"
                for f in feats
            )
            models_status[artifact_name] = {
                "target": meta.get("target"),
                "task_type": meta.get("task_type"),
                "n_features": int(meta.get("n_features", len(feats))),
                "status": "AVAILABLE" if exists else "MISSING_OPTIONAL_ARTIFACT",
                "used_by_live_runtime": False,
                "leakage_warning": has_panel_leak_cols,
                "fallback_behavior": "Online Hybrid RF + IsolationForest inference uses live 10-channel telemetry.",
            }

    if isinstance(noleak_metrics, dict) and noleak_metrics:
        nl_name = "structural_convergence_noleak.joblib"
        nl_exists = (clean_dir / nl_name).is_file()
        if nl_exists:
            available_count += 1
        else:
            missing_count += 1
        models_status[nl_name] = {
            "target": noleak_metrics.get("target"),
            "task_type": "classifier",
            "n_features": len(noleak_metrics.get("features_used", [])),
            "status": "AVAILABLE" if nl_exists else "MISSING_OPTIONAL_ARTIFACT",
            "used_by_live_runtime": False,
            "leakage_warning": False,
            "split_strategy": noleak_metrics.get("split_strategy"),
            "test_f1_macro": noleak_metrics.get("test_f1_macro"),
        }

    gpu_checkpoints: list[dict[str, Any]] = []
    if isinstance(gpu_entries, list):
        for entry in gpu_entries:
            if not isinstance(entry, dict):
                continue
            raw_ckpt = str(entry.get("checkpoint", ""))
            ckpt_name = Path(raw_ckpt.replace("\\", "/")).name if raw_ckpt else f"{entry.get('model', 'model')}_gru.pt"
            ckpt_exists = (clean_dir / ckpt_name).is_file()
            if ckpt_exists:
                available_count += 1
            else:
                missing_count += 1
            gpu_checkpoints.append({
                "model": entry.get("model"),
                "checkpoint_file": ckpt_name,
                "device": entry.get("device"),
                "test_samples": entry.get("test_samples"),
                "rmse": entry.get("rmse"),
                "r2": entry.get("r2"),
                "status": "AVAILABLE" if ckpt_exists else "MISSING_OPTIONAL_ARTIFACT",
                "used_by_live_runtime": False,
            })

    return {
        "runtime_rf_artifact": "AVAILABLE" if runtime_bundle is not None else "FALLBACK_UNSUPERVISED_ONLY",
        "runtime_features": runtime_features,
        "manifest_present": manifest_path.is_file(),
        "gpu_metrics_present": gpu_path.is_file(),
        "noleak_metrics_present": noleak_metrics_path.is_file(),
        "summary": {
            "total_optional_artifacts": available_count + missing_count,
            "available": available_count,
            "missing_optional": missing_count,
        },
        "models": models_status,
        "gpu_checkpoints": gpu_checkpoints,
        "setup_steps": [
            "python backend/scripts/train_rf_model.py",
            "python backend/scripts/train_real_datasets.py",
            "python backend/scripts/fix_structural_leakage.py",
        ],
    }


def load_optional_clean_artifact(artifact_name: str) -> dict[str, Any]:
    """Safely attempt to load an optional gitignored artifact without raising FileNotFoundError."""
    safe_name = Path(artifact_name).name
    target_path = CLEAN_ARTIFACTS_DIR / safe_name
    if not target_path.is_file():
        return {
            "available": False,
            "artifact": safe_name,
            "status": "MISSING_OPTIONAL_ARTIFACT",
            "fallback_active": True,
            "message": (
                f"Optional artifact '{safe_name}' is absent (gitignored for CI/fresh clones). "
                "Runtime inference uses live Hybrid RF + IsolationForest."
            ),
        }
    if safe_name.endswith(".pt"):
        return {
            "available": False,
            "artifact": safe_name,
            "status": "OFFLINE_PYTORCH_CHECKPOINT_ONLY",
            "fallback_active": True,
            "message": "PyTorch .pt checkpoints are offline research artifacts and not loaded in FastAPI runtime.",
        }
    try:
        payload = joblib.load(target_path)
        return {
            "available": True,
            "artifact": safe_name,
            "status": "AVAILABLE",
            "fallback_active": False,
            "payload": payload,
        }
    except Exception as exc:
        return {
            "available": False,
            "artifact": safe_name,
            "status": "LOAD_ERROR_FALLBACK",
            "fallback_active": True,
            "message": f"Failed to load optional artifact '{safe_name}': {type(exc).__name__}",
        }

FEATURE_LABELS: dict[str, tuple[str, str]] = {
    "mq4_adc": ("MQ-4 Methane ADC", "gas"),
    "mq135_adc": ("MQ-135 Air Quality ADC", "gas"),
    "mq2_adc": ("MQ-2 Flammable/Smoke ADC", "gas"),
    "ch4_ppm": ("CH4 Concentration (ppm)", "gas"),
    "co_ppm": ("CO Concentration (ppm)", "gas"),
    "h2s_ppm": ("H2S Concentration (ppm)", "gas"),
    "temp_c": ("DHT11 Temperature (C)", "environment"),
    "humidity_pct": ("DHT11 Humidity (%)", "environment"),
    "piezo_adc": ("Piezo Vibration ADC", "structural"),
    "piezo_vibration": ("Piezo Microseismic Vibration", "structural"),
    "hx711_raw": ("HX711 Load/Strain Raw", "structural"),
    "strain_hx711": ("HX711 Roof Support Strain", "structural"),
    "distance_cm": ("Ultrasonic Displacement (cm)", "structural"),
    "displacement_mm": ("Roof Displacement (mm)", "structural"),
    "tilt_deg": ("Structural Tilt Angle (deg)", "structural"),
    "accel_mag": ("MPU6050 Acceleration Magnitude (g)", "structural"),
    "gyro_mag": ("MPU6050 Gyroscope Magnitude (dps)", "structural"),
    "heart_rate_bpm": ("Miner Heart Rate (BPM)", "environment"),
    "spo2_pct": ("Miner Blood Oxygen SpO2 (%)", "environment"),
    "body_temp_c": ("Miner Body Temperature (C)", "environment"),
}


def _c_factor(n: int) -> float:
    """Average path length of unsuccessful search in a BST (Liu et al., 2008)."""
    if n <= 1:
        return 0.0
    if n == 2:
        return 1.0
    harmonic = math.log(n - 1) + 0.5772156649
    return 2.0 * harmonic - (2.0 * (n - 1) / n)


class _IsolationTree:
    """Single randomized isolation tree for anomaly path-length estimation."""

    def __init__(self, max_depth: int) -> None:
        self.max_depth = max_depth
        self.split_feat: int | None = None
        self.split_val: float = 0.0
        self.left: _IsolationTree | None = None
        self.right: _IsolationTree | None = None
        self.size: int = 0

    def fit(self, X: np.ndarray, depth: int, rng: np.random.Generator) -> "_IsolationTree":
        n, d = X.shape
        self.size = n
        if depth >= self.max_depth or n <= 1:
            return self
        feats = np.arange(d)
        rng.shuffle(feats)
        for feat in feats:
            col = X[:, feat]
            lo, hi = float(np.min(col)), float(np.max(col))
            if hi - lo > 1e-9:
                split = float(rng.uniform(lo, hi))
                left_mask = col < split
                if np.any(left_mask) and not np.all(left_mask):
                    self.split_feat = int(feat)
                    self.split_val = split
                    self.left = _IsolationTree(self.max_depth).fit(X[left_mask], depth + 1, rng)
                    self.right = _IsolationTree(self.max_depth).fit(X[~left_mask], depth + 1, rng)
                    return self
        return self

    def path_length(self, x: np.ndarray, depth: int = 0) -> float:
        if self.split_feat is None or self.left is None or self.right is None:
            return depth + _c_factor(self.size)
        if x[self.split_feat] < self.split_val:
            return self.left.path_length(x, depth + 1)
        return self.right.path_length(x, depth + 1)


def _isolation_forest_score(X_train: np.ndarray, x_curr: np.ndarray, n_trees: int = 80) -> float:
    """Return 0..100 anomaly score using an ensemble of NumPy isolation trees."""
    n = X_train.shape[0]
    mean = np.mean(X_train, axis=0)
    std = np.std(X_train, axis=0)
    std = np.where(std > 1e-6, std, 1.0)
    X_scaled = (X_train - mean) / std
    x_scaled = (x_curr - mean) / std

    sub_size = min(n, 64)
    max_depth = max(1, math.ceil(math.log2(max(2, sub_size))))
    rng = np.random.default_rng(42)
    c_n = max(1e-6, _c_factor(sub_size))

    depths = []
    for _ in range(n_trees):
        idx = rng.choice(n, size=sub_size, replace=False) if n > sub_size else np.arange(n)
        tree = _IsolationTree(max_depth=max_depth).fit(X_scaled[idx], 0, rng)
        depths.append(tree.path_length(x_scaled))

    avg_depth = float(np.mean(depths))
    raw_score = 2.0 ** (-avg_depth / c_n)
    return max(0.0, min(100.0, (raw_score - 0.50) * 240.0))


def _pca_correlation_residual_score(X_train: np.ndarray, x_curr: np.ndarray) -> float:
    """
    Measure multivariate correlation breakdown using SVD/PCA reconstruction residual
    on standardized features (NumPy-only, safe for small N and constant columns).
    """
    if X_train.shape[0] < 4 or X_train.shape[1] < 2:
        return 0.0
    mean = np.mean(X_train, axis=0)
    std = np.std(X_train, axis=0)
    active_cols = std > 1e-6
    if int(np.sum(active_cols)) < 2:
        return 0.0

    X_act = (X_train[:, active_cols] - mean[active_cols]) / std[active_cols]
    x_act = (x_curr[active_cols] - mean[active_cols]) / std[active_cols]

    # Retain top components explaining up to 85% variance (at least 1, at most d-1)
    _, s, vt = np.linalg.svd(X_act, full_matrices=False)
    eigvals = s ** 2
    total_var = float(np.sum(eigvals))
    if total_var <= 1e-9:
        return 0.0
    cum_ratio = np.cumsum(eigvals) / total_var
    k = int(np.searchsorted(cum_ratio, 0.85) + 1)
    k = max(1, min(k, X_act.shape[1] - 1))

    basis = vt[:k]  # shape (k, d_act)
    # Train residual baseline
    proj_train = (X_act @ basis.T) @ basis
    res_train = np.linalg.norm(X_act - proj_train, axis=1)
    res_med = float(np.median(res_train))
    res_mad = float(np.median(np.abs(res_train - res_med)))
    scale = max(res_mad * 1.4826, float(np.std(res_train)), 0.25)

    proj_curr = (x_act @ basis.T) @ basis
    res_curr = float(np.linalg.norm(x_act - proj_curr))
    z_res = max(0.0, (res_curr - res_med) / scale)
    return max(0.0, min(100.0, z_res * 16.0))


def _to_float(val: Any) -> float | None:
    if isinstance(val, (int, float)) and not isinstance(val, bool) and math.isfinite(float(val)):
        return float(val)
    return None


def extract_feature_vector(
    node_id: str,
    readings: dict[str, Any],
    health_sensors: dict[str, dict[str, Any]],
) -> tuple[dict[str, float], bool]:
    """Extract valid numeric features, skipping SENSOR_OFFLINE and FAULT channels."""
    features: dict[str, float] = {}

    def healthy(sensor_name: str) -> bool:
        st = health_sensors.get(sensor_name, {}).get("status")
        return st in ("GOOD", "DEGRADED", "STALE")

    if healthy("mq2_adc"):
        v = _to_float(readings.get("mq2_adc"))
        if v is not None:
            features["mq2_adc"] = v

    if healthy("dht11"):
        t = _to_float(readings.get("temp_c"))
        h = _to_float(readings.get("humidity_pct"))
        if t is not None:
            features["temp_c"] = t
        if h is not None:
            features["humidity_pct"] = h

    tilt_triggered = False
    is_structural = (
        node_id == "node_1"
        or "mq4_adc" in health_sensors
        or "mpu6050" in health_sensors
        or "piezo_adc" in health_sensors
    )
    if is_structural:
        for sensor_name, key in [
            ("mq4_adc", "mq4_adc"),
            ("mq135_adc", "mq135_adc"),
            ("piezo_adc", "piezo_adc"),
            ("hx711_raw", "hx711_raw"),
            ("ultrasonic_cm", "distance_cm"),
        ]:
            if healthy(sensor_name):
                v = _to_float(readings.get(key))
                if v is not None:
                    features[key] = v

        if healthy("mpu6050"):
            ax = _to_float(readings.get("accel_x"))
            ay = _to_float(readings.get("accel_y"))
            az = _to_float(readings.get("accel_z"))
            gx = _to_float(readings.get("gyro_x"))
            gy = _to_float(readings.get("gyro_y"))
            gz = _to_float(readings.get("gyro_z"))
            if None not in (ax, ay, az):
                features["accel_mag"] = math.sqrt(ax * ax + ay * ay + az * az)
            if None not in (gx, gy, gz):
                features["gyro_mag"] = math.sqrt(gx * gx + gy * gy + gz * gz)

        if healthy("sw520d_tilt"):
            tilt_triggered = bool(readings.get("tilt_detected"))

    # Additional calibrated gas and wearable physiological channels when explicitly provided
    for opt_key in ("ch4_ppm", "co_ppm", "h2s_ppm", "heart_rate_bpm", "spo2_pct", "body_temp_c"):
        if opt_key in readings:
            st = health_sensors.get(opt_key, {}).get("status")
            if st is None or st in ("GOOD", "DEGRADED", "STALE"):
                ov = _to_float(readings.get(opt_key))
                if ov is not None:
                    features[opt_key] = ov

    return features, tilt_triggered


_CHANNEL_NOISE_FLOORS: dict[str, float] = {
    "mq4_adc": 18.0,
    "mq2_adc": 18.0,
    "mq135_adc": 16.0,
    "piezo_adc": 22.0,
    "distance_cm": 0.8,
    "hx711_raw": 350.0,
    "temp_c": 0.5,
    "humidity_pct": 1.5,
    "accel_mag": 0.04,
    "gyro_mag": 0.3,
}


def _robust_z_score(
    value: float,
    history_vals: list[float],
    noise_floor: float = 0.0,
) -> tuple[float | None, float]:
    arr = np.asarray(history_vals, dtype=float)
    median = float(np.median(arr))
    mad = float(np.median(np.abs(arr - median)))
    std = float(np.std(arr))
    # Short-window stabilization: prevent small-window smoothing/MAD collapse false alarms
    short_window_scale = 1.0 + max(0, 24 - len(arr)) * 0.035
    if mad > 1e-6:
        effective_sigma = max(mad / 0.6745, 0.65 * std, noise_floor) * short_window_scale
        return (value - median) / effective_sigma, median
    if std > 1e-6:
        effective_sigma = max(std, noise_floor) * short_window_scale
        return (value - float(np.mean(arr))) / effective_sigma, median
    if abs(value - median) <= 1e-6:
        return 0.0, median
    return None, median


def _temporal_rate_score(
    current_feats: dict[str, float],
    per_feature_history: dict[str, list[float]],
) -> tuple[float, list[str]]:
    """Detect sudden step-changes compared to recent smoothed step-to-step deltas."""
    max_delta_z = 0.0
    rapid_notes: list[str] = []
    for k, val in current_feats.items():
        hist = per_feature_history.get(k, [])
        if len(hist) < 4:
            continue
        diffs = np.abs(np.diff(np.asarray(hist[-16:], dtype=float)))
        # Compare against 2-frame recent reference to prevent EMA smoothing vs raw mismatch false spikes
        recent_ref = float(0.65 * hist[-1] + 0.35 * hist[-2])
        curr_diff = abs(val - recent_ref)
        med_diff = float(np.median(diffs))
        mad_diff = float(np.median(np.abs(diffs - med_diff)))
        floor = _CHANNEL_NOISE_FLOORS.get(k, 1.0)
        scale = max(mad_diff * 1.4826, float(np.std(diffs)), floor)
        if med_diff < 1e-6 and curr_diff < 1e-6:
            continue
        dz = max(0.0, (curr_diff - med_diff) / scale)
        if dz > max_delta_z:
            max_delta_z = dz
        if dz >= 4.0:
            label = FEATURE_LABELS.get(k, (k, "environment"))[0]
            rapid_notes.append(f"{label} rate-of-change spike ({curr_diff:.1f} delta/step)")

    score = max(0.0, min(100.0, max_delta_z * 14.0))
    return score, rapid_notes[:3]


def _denoise_features(
    current_feats: dict[str, float],
    per_feature_history: dict[str, list[float]],
    tilt_triggered: bool,
) -> tuple[dict[str, float], list[str]]:
    """
    Lightweight per-node signal smoothing (rolling median + EMA).
    Damps isolated single-frame ADC noise spikes on multi-channel nodes without
    masking multi-domain hazards, tilt switches, or sustained >=2-frame anomalies.
    """
    if tilt_triggered or len(current_feats) < 2:
        # Single-channel or tilt-triggered: gentle EMA preserves rapid real spikes
        smoothed: dict[str, float] = {}
        for k, val in current_feats.items():
            hist = per_feature_history.get(k, [])
            if len(hist) >= 2:
                ema = hist[-1]
                for v in hist[-4:]:
                    ema = 0.65 * v + 0.35 * ema
                smoothed[k] = 0.85 * val + 0.15 * ema
            else:
                smoothed[k] = val
        return smoothed, []

    # Check how many channels exceed 3.0 sigma on the current frame vs previous frame
    curr_elevated: list[str] = []
    prev_elevated: set[str] = set()
    for k, val in current_feats.items():
        hist = per_feature_history.get(k, [])
        if len(hist) < 3:
            continue
        z_curr, _ = _robust_z_score(val, hist)
        if z_curr is None or abs(z_curr) >= 3.0:
            curr_elevated.append(k)
        if len(hist) >= 4:
            z_prev, _ = _robust_z_score(hist[-1], hist[:-1])
            if z_prev is None or abs(z_prev) >= 2.5:
                prev_elevated.add(k)

    # Isolated single-frame transient spike on 1 channel while all others are nominal
    isolated_transient = (
        len(current_feats) >= 3
        and len(curr_elevated) == 1
        and curr_elevated[0] not in prev_elevated
    )

    smoothed_feats: dict[str, float] = {}
    filtered_channels: list[str] = []
    for k, val in current_feats.items():
        hist = per_feature_history.get(k, [])
        if len(hist) < 2:
            smoothed_feats[k] = val
            continue
        roll_med = float(np.median([hist[-2], hist[-1], val]))
        ema = hist[-1]
        for v in hist[-4:]:
            ema = 0.60 * v + 0.40 * ema
        ema = 0.60 * val + 0.40 * ema

        if isolated_transient and k == curr_elevated[0]:
            smoothed_feats[k] = roll_med
            filtered_channels.append(k)
        else:
            smoothed_feats[k] = 0.85 * val + 0.15 * ema

    return smoothed_feats, filtered_channels


def _parse_optional_timestamp(ts: Any) -> datetime | None:
    if isinstance(ts, datetime):
        return ts if ts.tzinfo else ts.replace(tzinfo=timezone.utc)
    if isinstance(ts, str) and ts.strip():
        try:
            dt = datetime.fromisoformat(ts.strip().replace("Z", "+00:00"))
            return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)
        except ValueError:
            return None
    return None


def _is_valid_precursor_value(channel: str, val: Any, health_sensors: dict[str, dict[str, Any]]) -> float | None:
    """Return finite numeric reading for precursor calculation, excluding NULL/NaN/fault/pinned values."""
    sensor_key_map = {
        "distance_cm": "ultrasonic_cm",
        "accel_mag": "mpu6050",
        "gyro_mag": "mpu6050",
    }
    h_key = sensor_key_map.get(channel, channel)
    h_status = health_sensors.get(h_key, {}).get("status")
    if h_status in ("FAULT", "SENSOR_OFFLINE", "NOT_INSTALLED", "PIEZO_DISCONNECTED"):
        return None
    fval = _to_float(val)
    if fval is None:
        return None
    _, _, _, _, pinned_guard = _PRECURSOR_CHANNEL_SPECS[channel]
    if pinned_guard and fval in (0.0, 4095.0, -1.0):
        return None
    if channel == "hx711_raw" and fval == -1.0:
        return None
    return fval


def _window_slope_and_accel(t_arr: np.ndarray, v_arr: np.ndarray) -> tuple[float, float]:
    """Compute first derivative (units/min) and second derivative (units/min^2) on a window."""
    if len(t_arr) < 2 or float(np.ptp(t_arr)) < 1e-6:
        return 0.0, 0.0
    slope = _linear_slope(t_arr, v_arr)
    if len(t_arr) < 4:
        return float(slope), 0.0
    mid = max(2, len(t_arr) // 2)
    v_early = _linear_slope(t_arr[:mid], v_arr[:mid])
    v_late = _linear_slope(t_arr[mid - 1:], v_arr[mid - 1:])
    dt_span = max(0.05, 0.5 * (float(t_arr[-1]) - float(t_arr[0])))
    accel = (v_late - v_early) / dt_span
    return float(slope), float(accel)


def _empty_precursor_dynamics() -> dict[str, Any]:
    return {
        "horizon_minutes": [5, 15],
        "timestamp_mode": "sample_window_fallback",
        "overall_urgency": 0.0,
        "precursor_active": False,
        "pre_threshold_lead": False,
        "accelerating_channels": [],
        "leading_driver": None,
        "max_slope_5m": 0.0,
        "max_slope_15m": 0.0,
        "max_accel_5m": 0.0,
        "max_accel_15m": 0.0,
        "summary": "No sustained accelerating pre-accident precursor trend detected.",
        "channels": {},
    }


def _extract_precursor_dynamics(
    denoised_feats: dict[str, float],
    history_records: list[dict[str, Any]],
    health_sensors: dict[str, dict[str, Any]],
    packet_timestamp: datetime | str | None = None,
    thresholds: dict[str, float] | None = None,
    raw_readings: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """
    Compute 5-minute and 15-minute multi-horizon slope (1st derivative) and acceleration
    (2nd derivative) precursors across hazard channels using real timestamps when available
    and falling back safely to sample-window spacing when timestamps are absent or uniform.
    """
    thresholds = thresholds or {}
    sensitivity = float(
        thresholds.get("early_recall_sensitivity", EARLY_RECALL_CONFIG["sensitivity_multiplier"])
    )
    warn_urgency_cutoff = float(
        thresholds.get("precursor_warning_urgency", EARLY_RECALL_CONFIG["precursor_warning_urgency"])
    )

    records_with_curr: list[tuple[datetime | None, dict[str, Any], dict[str, dict[str, Any]]]] = []
    for rec in history_records:
        records_with_curr.append(
            (
                _parse_optional_timestamp(rec.get("timestamp")),
                rec.get("readings", {}),
                rec.get("health", {}).get("sensors", {}),
            )
        )
    # Current frame uses denoised healthy values merged with calibrated/HRI readings
    curr_readings: dict[str, Any] = {**(raw_readings or {}), **denoised_feats}
    records_with_curr.append((_parse_optional_timestamp(packet_timestamp), curr_readings, health_sensors))

    parsed_ts = [item[0] for item in records_with_curr]
    valid_ts = [ts for ts in parsed_ts if ts is not None]
    using_real_timestamps = False
    t_all_min: list[float] = []

    if len(valid_ts) >= max(4, len(records_with_curr) // 2) and parsed_ts[-1] is not None:
        span_sec = (max(valid_ts) - min(valid_ts)).total_seconds()
        if span_sec >= 1.0:
            using_real_timestamps = True
            t0 = valid_ts[0]
            last_t = 0.0
            for idx, ts in enumerate(parsed_ts):
                if ts is not None:
                    val_t = (ts - t0).total_seconds() / 60.0
                    last_t = max(last_t, val_t)
                    t_all_min.append(val_t)
                else:
                    est_t = idx * DEFAULT_SAMPLE_INTERVAL_MINUTES
                    last_t = max(last_t, est_t)
                    t_all_min.append(last_t)

    if not using_real_timestamps:
        t_all_min = [idx * DEFAULT_SAMPLE_INTERVAL_MINUTES for idx in range(len(records_with_curr))]

    channel_metrics: dict[str, dict[str, Any]] = {}
    accelerating_channels: list[str] = []
    max_urgency = 0.0
    leading_driver: str | None = None
    any_below_crit_lead = False
    max_abs_slope_5m = 0.0
    max_abs_slope_15m = 0.0
    max_abs_accel_5m = 0.0
    max_abs_accel_15m = 0.0

    for ch, (direction, min_rate, min_shift, crit_cutoff, _) in _PRECURSOR_CHANNEL_SPECS.items():
        pts: list[tuple[float, float, float]] = []  # (t_min, trend_val, raw_val)
        for idx, (_, rd, hs) in enumerate(records_with_curr):
            raw_v: Any
            if ch in ("accel_mag", "gyro_mag") and ch not in rd:
                axes = ("accel_x", "accel_y", "accel_z") if ch == "accel_mag" else ("gyro_x", "gyro_y", "gyro_z")
                axis_vals = [_to_float(rd.get(a)) for a in axes]
                if any(av is None for av in axis_vals):
                    raw_v = None
                else:
                    raw_v = math.sqrt(sum(float(av) ** 2 for av in axis_vals if av is not None))
            else:
                raw_v = rd.get(ch)

            v_clean = _is_valid_precursor_value(ch, raw_v, hs)
            if v_clean is None:
                continue
            trend_v = abs(v_clean - 1.0) if ch == "accel_mag" else v_clean
            pts.append((t_all_min[idx], trend_v, v_clean))

        if len(pts) < 4:
            continue

        t_arr = np.asarray([p[0] for p in pts], dtype=float)
        v_arr = np.asarray([p[1] for p in pts], dtype=float)
        raw_latest = pts[-1][2]

        if using_real_timestamps:
            t_end = float(t_arr[-1])
            mask_5 = t_arr >= (t_end - PRECURSOR_SHORT_HORIZON_MINUTES)
            mask_15 = t_arr >= (t_end - PRECURSOR_LONG_HORIZON_MINUTES)
            idx_5 = np.where(mask_5)[0]
            idx_15 = np.where(mask_15)[0]
            if len(idx_5) < 4:
                t5, v5 = t_arr[-min(4, len(t_arr)):], v_arr[-min(4, len(v_arr)):]
            else:
                t5, v5 = t_arr[idx_5], v_arr[idx_5]
            if len(idx_15) < 4:
                t15, v15 = t_arr[-min(12, len(t_arr)):], v_arr[-min(12, len(v_arr)):]
            else:
                t15, v15 = t_arr[idx_15], v_arr[idx_15]
        else:
            short_n = max(4, min(len(pts), max(4, len(pts) // 3)))
            t5, v5 = t_arr[-short_n:], v_arr[-short_n:]
            t15, v15 = t_arr[-min(48, len(pts)):], v_arr[-min(48, len(pts)):]

        slope_5m, accel_5m = _window_slope_and_accel(t5, v5)
        slope_15m, accel_15m = _window_slope_and_accel(t15, v15)

        s5 = slope_5m * direction
        s15 = slope_15m * direction
        a5 = accel_5m * direction
        a15 = accel_15m * direction

        # Estimate empirical noise floor from baseline portion of the 15m window
        base_split = max(3, len(v15) - max(3, len(v15) // 3))
        v_base_slice = v15[:base_split]
        v_base_med = float(np.median(v_base_slice))
        v_base_mad = float(np.median(np.abs(v_base_slice - v_base_med)))
        v_base_sigma = max(v_base_mad * 1.4826, float(np.std(v_base_slice)))
        span_5 = max(0.20, float(t5[-1] - t5[0]))
        span_15 = max(0.35, float(t15[-1] - t15[0]))

        val_noise = max(2.2 * v_base_sigma, min_shift)
        rate_noise_5 = max(min_rate, val_noise / max(0.25, span_5))
        rate_noise_15 = max(min_rate, val_noise / max(0.50, span_15))
        accel_noise_5 = max(min_rate, rate_noise_5 / max(0.25, 0.5 * span_5))
        accel_noise_15 = max(min_rate * 0.5, rate_noise_15 / max(0.50, 0.5 * span_15))

        net_shift = (float(v_arr[-1]) - v_base_med) * direction
        slope_ok = (s5 > rate_noise_5 * 0.75) or (s15 > rate_noise_15 * 0.85)
        accel_ok = (
            (a5 > accel_noise_5 * 0.35)
            or (a15 > accel_noise_15 * 0.45)
            or (s15 > rate_noise_15 * 0.65 and s5 > s15 * 1.15)
        )
        # Check directional acceleration: both velocity + acceleration trending in hazard direction
        accelerating = bool(slope_ok and accel_ok and net_shift > val_noise)

        if max(s5, s15) > 0.0 and net_shift > val_noise * 0.85:
            slope_strength = max(s5 / (rate_noise_5 * 2.0), s15 / (rate_noise_15 * 2.0))
            accel_strength = max(0.0, a5 / (accel_noise_5 * 1.25), a15 / (accel_noise_15 * 1.25))
            steep_bonus = 0.14 if (s15 > 0.0 and s5 > s15 * 1.15) else 0.0
            raw_urgency = (
                0.55 * min(1.5, slope_strength)
                + 0.45 * min(1.5, accel_strength)
                + steep_bonus
            ) * sensitivity
            if not accelerating:
                raw_urgency = min(0.42 * sensitivity, raw_urgency * 0.55)
            ch_urgency = round(min(1.5, max(0.0, raw_urgency)), 3)
        else:
            ch_urgency = 0.0

        below_crit = bool(
            (direction > 0 and raw_latest < crit_cutoff)
            or (direction < 0 and raw_latest > crit_cutoff)
        )
        if accelerating:
            accelerating_channels.append(ch)
            if below_crit:
                any_below_crit_lead = True

        if ch_urgency > max_urgency:
            max_urgency = ch_urgency
            leading_driver = ch

        max_abs_slope_5m = max(max_abs_slope_5m, abs(slope_5m))
        max_abs_slope_15m = max(max_abs_slope_15m, abs(slope_15m))
        max_abs_accel_5m = max(max_abs_accel_5m, abs(accel_5m))
        max_abs_accel_15m = max(max_abs_accel_15m, abs(accel_15m))

        channel_metrics[ch] = {
            "slope_5m": round(slope_5m, 4),
            "slope_15m": round(slope_15m, 4),
            "accel_5m": round(accel_5m, 4),
            "accel_15m": round(accel_15m, 4),
            "urgency": ch_urgency,
            "accelerating": accelerating,
            "below_critical_cutoff": below_crit,
            "samples": len(pts),
        }

    # Combine peak urgency with multi-channel precursor synergy
    multi_channel_bonus = 0.12 if len(accelerating_channels) >= 2 else 0.0
    overall_urgency = round(min(1.5, max_urgency + multi_channel_bonus), 3)
    precursor_active = bool(accelerating_channels and overall_urgency >= warn_urgency_cutoff)
    pre_threshold_lead = bool(precursor_active and any_below_crit_lead)

    if precursor_active and leading_driver is not None:
        ld_label = FEATURE_LABELS.get(leading_driver, (leading_driver, "structural"))[0]
        ld_m = channel_metrics[leading_driver]
        summary = (
            f"Pre-threshold accelerating trend on {ld_label} "
            f"(slope_5m={ld_m['slope_5m']:+.2f}/min, accel_5m={ld_m['accel_5m']:+.2f}/min², "
            f"urgency={overall_urgency:.2f})."
        )
    else:
        summary = "No sustained accelerating pre-accident precursor trend detected."

    return {
        "experimental": True,
        "experimental_notice": "Experimental 5m/15m precursor kinematic score — not validated on real underground mine failure datasets.",
        "horizon_minutes": [5, 15],
        "timestamp_mode": "real_timestamps" if using_real_timestamps else "sample_window_fallback",
        "overall_urgency": overall_urgency,
        "precursor_active": precursor_active,
        "pre_threshold_lead": pre_threshold_lead,
        "accelerating_channels": accelerating_channels,
        "leading_driver": leading_driver,
        "max_slope_5m": round(max_abs_slope_5m, 4),
        "max_slope_15m": round(max_abs_slope_15m, 4),
        "max_accel_5m": round(max_abs_accel_5m, 4),
        "max_accel_15m": round(max_abs_accel_15m, 4),
        "summary": summary,
        "channels": channel_metrics,
    }


def _extract_rolling_temporal_features(
    feats: dict[str, float],
    per_feature_history: dict[str, list[float]],
) -> dict[str, float]:
    """Compute null-safe short (3-frame) & medium (10-frame) deltas and max MAD Z-score."""
    short_deltas: list[float] = []
    medium_deltas: list[float] = []
    mad_zs: list[float] = []

    for k, val in feats.items():
        if not isinstance(val, (int, float)) or isinstance(val, bool) or not math.isfinite(val):
            continue
        hist = [float(v) for v in per_feature_history.get(k, []) if math.isfinite(float(v))]
        if len(hist) >= 3:
            short_base = float(np.median(hist[-3:]))
            short_deltas.append(abs(val - short_base) / max(1.0, abs(short_base)))
        if len(hist) >= 10:
            med_base = float(np.median(hist[-10:]))
            medium_deltas.append(abs(val - med_base) / max(1.0, abs(med_base)))
        if len(hist) >= 4:
            z, _ = _robust_z_score(val, hist)
            if z is not None and math.isfinite(z):
                mad_zs.append(abs(z))

    return {
        "short_delta_3": round(float(max(short_deltas)) if short_deltas else 0.0, 4),
        "medium_delta_10": round(float(max(medium_deltas)) if medium_deltas else 0.0, 4),
        "max_mad_z": round(float(max(mad_zs)) if mad_zs else 0.0, 2),
    }


def _extract_cross_sensor_features(
    feats: dict[str, float],
    per_feature_history: dict[str, list[float]],
) -> dict[str, float]:
    """Derive multi-channel gas plume and structural energy indices for explainability."""
    gas_ratios: list[float] = []
    for k in ("mq4_adc", "mq2_adc", "mq135_adc"):
        if k in feats and per_feature_history.get(k):
            base = max(50.0, float(np.median(per_feature_history[k])))
            gas_ratios.append(max(0.0, feats[k] / base))
    gas_composite_ratio = round(float(np.mean(gas_ratios)), 3) if gas_ratios else 1.0

    piezo_ratio = 1.0
    if "piezo_adc" in feats and per_feature_history.get("piezo_adc"):
        base_p = max(25.0, float(np.median(per_feature_history["piezo_adc"])))
        piezo_ratio = max(0.0, feats["piezo_adc"] / base_p)

    imu_dev = abs(feats.get("accel_mag", 1.0) - 1.0)
    roof_drop = 0.0
    disp_vel = 0.0
    if "distance_cm" in feats and per_feature_history.get("distance_cm"):
        hist_d = per_feature_history["distance_cm"]
        base_d = float(np.median(hist_d))
        roof_drop = max(0.0, base_d - feats["distance_cm"])
        prev_d = float(hist_d[-1])
        disp_vel = round((feats["distance_cm"] - prev_d) / 2.5, 4)

    piezo_hist = [float(v) for v in per_feature_history.get("piezo_adc", []) if math.isfinite(float(v))]
    if "piezo_adc" in feats:
        piezo_hist = [*piezo_hist[-7:], float(feats["piezo_adc"])]
    piezo_rms = round(float(np.sqrt(np.mean(np.square(piezo_hist)))), 2) if piezo_hist else 0.0

    structural_energy = round(
        float(max(0.0, (piezo_ratio - 1.0) * 1.5 + imu_dev * 12.0 + roof_drop * 0.35)),
        3,
    )
    if piezo_ratio > 1.3 and imu_dev > 0.08:
        coherence = round(min(1.0, (piezo_ratio / 4.0) * 0.5 + imu_dev * 1.2), 3)
    elif piezo_ratio <= 1.2 and imu_dev <= 0.06:
        coherence = 0.95
    else:
        coherence = 0.45

    return {
        "gas_composite_ratio": gas_composite_ratio,
        "structural_energy_index": structural_energy,
        "seismic_imu_coherence": coherence,
        "displacement_velocity_cm_s": disp_vel,
        "piezo_rms_energy": piezo_rms,
    }


def _calibrate_class_probabilities(raw_probs: dict[str, float], temperature: float = 1.15) -> dict[str, float]:
    """Apply mild temperature smoothing so balanced RF posteriors avoid hard 0/1 overconfidence."""
    eps = 1e-4
    inv_t = 1.0 / max(1.0, temperature)
    scaled = {
        cls: max(eps, float(p)) ** inv_t
        for cls, p in raw_probs.items()
    }
    total = sum(scaled.values()) or 1.0
    calibrated = {cls: round(val / total, 4) for cls, val in scaled.items()}
    # Keep exact sum close to 1.0
    diff = round(1.0 - sum(calibrated.values()), 4)
    if calibrated:
        top_cls = max(calibrated.items(), key=lambda item: item[1])[0]
        calibrated[top_cls] = round(max(0.0, min(1.0, calibrated[top_cls] + diff)), 4)
    return calibrated


def _score_random_forest(
    feats: dict[str, float],
    per_feature_history: dict[str, list[float]],
) -> dict[str, Any]:
    """Evaluate the supervised Random Forest model on the 10-channel feature vector."""
    bundle = _load_rf_bundle()
    if bundle is None:
        return {
            "available": False,
            "rf_probability": 0.0,
            "rf_hazard_score": 0.0,
            "rf_predicted_class": "SAFE",
            "rf_class_probabilities": {"SAFE": 1.0, "WARNING": 0.0, "CRITICAL": 0.0},
            "calibration_method": "none",
        }

    feat_names = bundle["feature_names"]
    defaults = bundle["neutral_defaults"]
    classes = bundle["classes"]

    row = []
    for name in feat_names:
        if name in feats:
            row.append(float(feats[name]))
        elif name in per_feature_history and per_feature_history[name]:
            row.append(float(np.median(per_feature_history[name])))
        else:
            row.append(float(defaults.get(name, 0.0)))

    X_rf = np.asarray([row], dtype=float)
    probs = predict_forest_proba(bundle["trees"], X_rf)[0]
    raw_class_probs = {
        str(cls): float(p)
        for cls, p in zip(classes, probs)
    }
    for cls in ("SAFE", "WARNING", "CRITICAL"):
        raw_class_probs.setdefault(cls, 0.0)

    class_probs = _calibrate_class_probabilities(raw_class_probs, temperature=1.15)
    pred_class = max(class_probs.items(), key=lambda item: item[1])[0]
    hazard_prob = round(min(1.0, class_probs["WARNING"] + class_probs["CRITICAL"]), 4)
    rf_hazard_score = round(min(100.0, 100.0 * (0.55 * class_probs["WARNING"] + 1.0 * class_probs["CRITICAL"])), 2)
    return {
        "available": True,
        "rf_probability": hazard_prob,
        "rf_hazard_score": rf_hazard_score,
        "rf_predicted_class": pred_class,
        "rf_class_probabilities": class_probs,
        "calibration_method": "temperature_balanced_rf",
        "rf_input_row": row,
    }


def _compute_feature_attributions(
    bundle: dict[str, Any] | None,
    rf_out: dict[str, Any],
    common_keys: list[str],
    denoised_feats: dict[str, float],
    per_feature_history: dict[str, list[float]],
    contributors: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    """Compute signed percentage contribution per sensor channel via baseline perturbation."""
    if bundle is not None and rf_out.get("available") and "rf_input_row" in rf_out:
        feat_names: list[str] = bundle["feature_names"]
        defaults: dict[str, float] = bundle["neutral_defaults"]
        classes: list[str] = bundle["classes"]
        base_row = list(rf_out["rf_input_row"])
        base_prob = float(rf_out["rf_probability"])

        baseline_vals: dict[str, float] = {}
        for name in feat_names:
            if name in per_feature_history and per_feature_history[name]:
                baseline_vals[name] = float(np.median(per_feature_history[name]))
            else:
                baseline_vals[name] = float(defaults.get(name, 0.0))

        raw_deltas: list[tuple[str, float]] = []
        for idx, name in enumerate(feat_names):
            if name not in common_keys:
                continue
            perturbed = list(base_row)
            perturbed[idx] = baseline_vals[name]
            probs = predict_forest_proba(bundle["trees"], np.asarray([perturbed], dtype=float))[0]
            p_map = {str(c): float(p) for c, p in zip(classes, probs)}
            p_haz = p_map.get("WARNING", 0.0) + p_map.get("CRITICAL", 0.0)
            raw_deltas.append((name, base_prob - p_haz))

        total_abs = sum(abs(d) for _, d in raw_deltas)
        if total_abs > 1e-6:
            attrs = [
                {
                    "feature": name,
                    "label": FEATURE_LABELS.get(name, (name, "environment"))[0],
                    "impact_pct": round((delta / total_abs) * 100.0, 1),
                }
                for name, delta in raw_deltas
                if abs(delta) > 1e-6
            ]
            attrs.sort(key=lambda item: abs(item["impact_pct"]), reverse=True)
            if attrs:
                return attrs[:6]

    # Fallback attribution from statistical z-scores when RF delta is flat
    z_total = sum(c["abs_z"] for c in contributors if c["feature"] != "sw520d_tilt")
    if z_total <= 1e-6:
        return [
            {
                "feature": k,
                "label": FEATURE_LABELS.get(k, (k, "environment"))[0],
                "impact_pct": 0.0,
            }
            for k in common_keys[:4]
        ]
    attrs = []
    for c in contributors:
        if c["feature"] == "sw520d_tilt":
            continue
        sign = 1.0 if (c["z_score"] is None or c["z_score"] >= 0) else -1.0
        # For distance_cm dropping (roof sag), negative delta increases hazard -> positive impact
        if c["feature"] == "distance_cm" and c["z_score"] is not None and c["z_score"] < 0:
            sign = 1.0
        pct = round(sign * (c["abs_z"] / z_total) * 100.0, 1)
        attrs.append({"feature": c["feature"], "label": c["label"], "impact_pct": pct})
    attrs.sort(key=lambda item: abs(item["impact_pct"]), reverse=True)
    return attrs[:6]


def _extract_worker_vitals(readings: dict[str, Any]) -> tuple[dict[str, Any] | None, bool, bool]:
    """Evaluate optional Smart Miner Helmet/Vest vitals cleanly without affecting RF channels."""
    w_hr = _to_float(readings.get("heart_rate_bpm") if readings.get("heart_rate_bpm") is not None else readings.get("worker_hr_bpm"))
    w_spo2 = _to_float(readings.get("spo2_pct") if readings.get("spo2_pct") is not None else readings.get("worker_spo2_pct"))
    w_temp = _to_float(readings.get("body_temp_c") if readings.get("body_temp_c") is not None else readings.get("worker_body_temp_c"))
    w_fall = bool(readings.get("fall_detected") or readings.get("worker_fall_detected"))
    w_sos = bool(readings.get("sos_pressed") or readings.get("worker_sos_active"))
    worker_id = str(readings["worker_id"]).strip() if readings.get("worker_id") else None
    worker_name = str(readings["worker_name"]).strip() if readings.get("worker_name") else None
    battery_pct = _to_float(readings.get("helmet_battery_pct") if readings.get("helmet_battery_pct") is not None else readings.get("battery_pct"))
    link_mode = str(readings["vest_link_mode"]).strip() if readings.get("vest_link_mode") else None
    local_alarm = bool(readings.get("local_alarm_active", False) or readings.get("buzzer_state", False))

    if not (
        any(v is not None for v in (w_hr, w_spo2, w_temp))
        or w_fall
        or w_sos
        or worker_id
        or worker_name
    ):
        return None, False, False

    worker_critical = bool(
        w_sos
        or w_fall
        or (w_spo2 is not None and w_spo2 < 90.0)
        or (w_hr is not None and w_hr >= 145.0)
        or (w_temp is not None and w_temp >= 39.5)
    )
    worker_warning = bool(
        not worker_critical
        and (
            (w_spo2 is not None and w_spo2 < 94.0)
            or (w_hr is not None and w_hr >= 115.0)
            or (w_temp is not None and w_temp >= 38.2)
        )
    )
    vitals = {
        "worker_id": worker_id,
        "worker_name": worker_name,
        "helmet_battery_pct": battery_pct,
        "vest_link_mode": link_mode,
        "local_alarm_active": local_alarm,
        "heart_rate_bpm": w_hr,
        "spo2_pct": w_spo2,
        "body_temp_c": w_temp,
        "fall_detected": w_fall,
        "sos_active": w_sos,
        "sos_pressed": w_sos,
        "status": "CRITICAL" if worker_critical else ("WARNING" if worker_warning else "SAFE"),
    }
    return vitals, worker_critical, worker_warning


def estimate_rssi_tunnel_zone(node_id: str, readings: dict[str, Any]) -> dict[str, Any]:
    """Estimate underground tunnel sector from LoRa anchor RSSI map or primary gateway link."""
    if str(readings.get("muster_status") or "").strip().upper() == "SURFACE_MUSTERED":
        return {
            "localized_zone": "Surface Mustered",
            "strongest_anchor": "surface_portal_gate",
            "anchor_rssi_dbm": _to_float(readings.get("lora_rssi") if readings.get("lora_rssi") is not None else readings.get("rssi_dbm")),
            "lora_snr": _to_float(readings.get("lora_snr") if readings.get("lora_snr") is not None else readings.get("snr_db")),
            "method": "explicit_surface_muster",
        }

    anchor_map = readings.get("anchor_rssi_map")
    strongest_anchor: str | None = None
    strongest_rssi: float | None = None
    method = "gateway_rssi_tier"

    if isinstance(anchor_map, dict) and anchor_map:
        best_val = -999.0
        for anchor_id, raw_val in anchor_map.items():
            val = _to_float(raw_val)
            if val is not None and val > best_val:
                best_val = val
                strongest_anchor = str(anchor_id).strip()
                strongest_rssi = val
        if strongest_anchor is not None:
            method = "anchor_rssi_triangulation"

    if strongest_rssi is None:
        strongest_rssi = _to_float(readings.get("lora_rssi") if readings.get("lora_rssi") is not None else readings.get("rssi_dbm"))
        strongest_anchor = strongest_anchor or node_id

    snr_val = _to_float(readings.get("lora_snr") if readings.get("lora_snr") is not None else readings.get("snr_db"))

    anchor_low = (strongest_anchor or "").lower()
    if method == "anchor_rssi_triangulation":
        if any(tag in anchor_low for tag in ("portal", "surface", "node_1", "zone_a", "entry")):
            zone = "Portal / Zone A"
        elif any(tag in anchor_low for tag in ("mid", "node_2", "zone_b", "drift", "shaft")):
            zone = "Mid-Shaft / Zone B"
        elif any(tag in anchor_low for tag in ("deep", "face", "node_3", "node_4", "zone_c")):
            zone = "Deep Face / Zone C"
        elif strongest_rssi is not None and strongest_rssi >= -62.0:
            zone = "Portal / Zone A"
        elif strongest_rssi is not None and strongest_rssi >= -82.0:
            zone = "Mid-Shaft / Zone B"
        else:
            zone = "Deep Face / Zone C"
    elif strongest_rssi is not None:
        if strongest_rssi >= -62.0:
            zone = "Portal / Zone A"
        elif strongest_rssi >= -82.0:
            zone = "Mid-Shaft / Zone B"
        else:
            zone = "Deep Face / Zone C"
    else:
        if "node_1" in anchor_low or "surface" in anchor_low:
            zone = "Portal / Zone A"
        elif "node_2" in anchor_low:
            zone = "Mid-Shaft / Zone B"
        else:
            zone = "Unlocalized (No RSSI)"

    return {
        "localized_zone": zone,
        "strongest_anchor": strongest_anchor,
        "anchor_rssi_dbm": round(strongest_rssi, 1) if strongest_rssi is not None else None,
        "lora_snr": round(snr_val, 1) if snr_val is not None else None,
        "method": method,
    }


def _compute_exposure_and_fatigue(
    readings: dict[str, Any],
    history_records: list[dict[str, Any]] | None = None,
    packet_timestamp: Any = None,
) -> dict[str, Any]:
    """
    Compute rolling 15-min STEL and 8-hr TWA toxic gas dose (%) plus physiological Heat-Fatigue Score (0-100).
    Uses safe ACGIH/DGMS reference ceilings without ever coercing missing sensors to 0.
    """
    history_records = history_records or []
    curr_ts = _parse_optional_timestamp(packet_timestamp) or _parse_optional_timestamp(readings.get("timestamp"))

    # Build chronological series of valid gas samples (timestamp_min_ago, co_ppm, h2s_ppm, ch4_ppm)
    samples: list[tuple[float, float | None, float | None, float | None]] = []
    for rec in history_records:
        r = rec.get("readings") or {}
        co = _to_float(r.get("co_ppm"))
        h2s = _to_float(r.get("h2s_ppm"))
        ch4 = _to_float(r.get("ch4_ppm"))
        if co is None and h2s is None and ch4 is None:
            continue
        ts = _parse_optional_timestamp(rec.get("timestamp"))
        if curr_ts is not None and ts is not None:
            age_min = max(0.0, (curr_ts - ts).total_seconds() / 60.0)
        else:
            age_min = float(len(history_records) - len(samples)) * 1.0
        samples.append((age_min, co, h2s, ch4))

    co_curr = _to_float(readings.get("co_ppm"))
    h2s_curr = _to_float(readings.get("h2s_ppm"))
    ch4_curr = _to_float(readings.get("ch4_ppm"))
    if any(v is not None for v in (co_curr, h2s_curr, ch4_curr)):
        samples.append((0.0, co_curr, h2s_curr, ch4_curr))

    # 15-min STEL averages (CO=100 ppm STEL, H2S=15 ppm STEL)
    stel_window = [s for s in samples if s[0] <= 15.0]
    co_15 = [s[1] for s in stel_window if s[1] is not None]
    h2s_15 = [s[2] for s in stel_window if s[2] is not None]
    co_15_mean = sum(co_15) / len(co_15) if co_15 else None
    h2s_15_mean = sum(h2s_15) / len(h2s_15) if h2s_15 else None

    # 8-hr TWA cumulative dose (CO=25 ppm TWA, H2S=10 ppm TWA across 480 min)
    twa_window = [s for s in samples if s[0] <= 480.0]
    co_8h = [s[1] for s in twa_window if s[1] is not None]
    h2s_8h = [s[2] for s in twa_window if s[2] is not None]
    observed_span_min = max(15.0, max((s[0] for s in twa_window), default=15.0)) if twa_window else 0.0
    twa_weight = min(1.0, observed_span_min / 480.0) if observed_span_min > 0.0 else 0.0
    co_8h_mean = sum(co_8h) / len(co_8h) if co_8h else None
    h2s_8h_mean = sum(h2s_8h) / len(h2s_8h) if h2s_8h else None

    cal_flag = str(readings.get("calibration_status", "")).strip().upper()
    ppm_uncalibrated = cal_flag in {"NOT_CALIBRATED", "UNCALIBRATED"} or (readings.get("ppm_calibrated") is False)
    has_calibrated_ppm = (
        not ppm_uncalibrated
        and any(v is not None for v in (co_15_mean, h2s_15_mean, co_8h_mean, h2s_8h_mean))
    )

    stel_15m_pct: float | None = None
    twa_8h_pct: float | None = None
    if has_calibrated_ppm:
        stel_val = 0.0
        if co_15_mean is not None:
            stel_val += (co_15_mean / 100.0) * 100.0
        if h2s_15_mean is not None:
            stel_val += (h2s_15_mean / 15.0) * 100.0
        stel_15m_pct = round(min(999.0, stel_val), 1)

        twa_val = 0.0
        if co_8h_mean is not None:
            twa_val += (co_8h_mean / 25.0) * 100.0 * twa_weight
        if h2s_8h_mean is not None:
            twa_val += (h2s_8h_mean / 10.0) * 100.0 * twa_weight
        twa_8h_pct = round(min(999.0, twa_val), 1)

    # Heat-Fatigue Score (0 - 100) from sustained HR, body temp, and ambient heat/humidity
    hr_curr = _to_float(readings.get("heart_rate_bpm") if readings.get("heart_rate_bpm") is not None else readings.get("worker_hr_bpm"))
    btemp_curr = _to_float(readings.get("body_temp_c") if readings.get("body_temp_c") is not None else readings.get("worker_body_temp_c"))
    amb_temp = _to_float(readings.get("temperature_c") if readings.get("temperature_c") is not None else readings.get("temp_c"))
    amb_hum = _to_float(readings.get("humidity_pct"))

    hr_pts = min(40.0, max(0.0, ((hr_curr - 95.0) / 65.0) * 40.0)) if hr_curr is not None else 0.0
    btemp_pts = min(35.0, max(0.0, ((btemp_curr - 37.2) / 2.3) * 35.0)) if btemp_curr is not None else 0.0
    amb_t_pts = min(15.0, max(0.0, ((amb_temp - 26.0) / 14.0) * 15.0)) if amb_temp is not None else 0.0
    amb_h_pts = min(10.0, max(0.0, ((amb_hum - 65.0) / 30.0) * 10.0)) if amb_hum is not None else 0.0
    heat_fatigue_score = round(min(100.0, hr_pts + btemp_pts + amb_t_pts + amb_h_pts), 1)

    fatigue_status = (
        "CRITICAL"
        if heat_fatigue_score >= 78.0
        else ("ELEVATED" if heat_fatigue_score >= 48.0 else ("MODERATE" if heat_fatigue_score >= 25.0 else "NOMINAL"))
    )
    if not has_calibrated_ppm:
        dose_status = "UNAVAILABLE_UNCALIBRATED"
    elif (stel_15m_pct or 0.0) >= 100.0 or (twa_8h_pct or 0.0) >= 100.0:
        dose_status = "CRITICAL"
    elif (stel_15m_pct or 0.0) >= 60.0 or (twa_8h_pct or 0.0) >= 50.0:
        dose_status = "ELEVATED"
    else:
        dose_status = "NOMINAL"

    factors: list[str] = []
    if stel_15m_pct is not None and stel_15m_pct >= 60.0:
        factors.append(f"15-min STEL toxic gas burden at {stel_15m_pct:.1f}%")
    if twa_8h_pct is not None and twa_8h_pct >= 50.0:
        factors.append(f"8-hr shift TWA cumulative dose at {twa_8h_pct:.1f}%")
    if not has_calibrated_ppm:
        factors.append("Calibrated ppm CO/H2S sensor required for TWA/STEL dose calculation (raw ADC ignored)")
    if heat_fatigue_score >= 48.0:
        factors.append(f"Physiological heat-fatigue index {heat_fatigue_score:.1f}/100 ({fatigue_status})")

    return {
        "available": any(v is not None for v in (co_15_mean, h2s_15_mean, hr_curr, btemp_curr, amb_temp)),
        "calibrated_ppm_required": True,
        "calibration_verified": has_calibrated_ppm,
        "stel_15m_pct": stel_15m_pct,
        "twa_8h_pct": twa_8h_pct,
        "co_15m_mean_ppm": round(co_15_mean, 2) if (has_calibrated_ppm and co_15_mean is not None) else None,
        "h2s_15m_mean_ppm": round(h2s_15_mean, 2) if (has_calibrated_ppm and h2s_15_mean is not None) else None,
        "heat_fatigue_score": heat_fatigue_score,
        "fatigue_status": fatigue_status,
        "dose_status": dose_status,
        "exposure_factors": factors,
    }


def _evaluate_hri_worker_assessment(
    readings: dict[str, Any],
    *,
    node_id: str = "wearable_node",
    worker_vitals: dict[str, Any] | None,
    worker_critical: bool,
    worker_warning: bool,
    domain_max: dict[str, float],
    precursor_dynamics: dict[str, Any],
    microseismic_fft: dict[str, Any] | None = None,
    tilt_triggered: bool = False,
    exposure_and_fatigue: dict[str, Any] | None = None,
) -> tuple[dict[str, Any], bool, bool]:
    """
    Perform cross-domain HRI fusion across gas, structural convergence, microseismic energy,
    and wearable miner physiological state. Returns (hri_assessment, compound_critical, compound_warning).
    """
    acc_ch = set(precursor_dynamics.get("accelerating_channels", []))
    ch4_ppm = _to_float(readings.get("ch4_ppm"))
    co_ppm = _to_float(readings.get("co_ppm"))
    h2s_ppm = _to_float(readings.get("h2s_ppm"))

    gas_elevated = bool(
        domain_max.get("gas", 0.0) >= 2.5
        or any(ch in acc_ch for ch in ("mq4_adc", "mq2_adc", "mq135_adc", "ch4_ppm", "co_ppm", "h2s_ppm"))
        or (ch4_ppm is not None and ch4_ppm >= 2500.0)
        or (co_ppm is not None and co_ppm >= 35.0)
        or (h2s_ppm is not None and h2s_ppm >= 10.0)
    )
    physio_stress = bool(
        worker_vitals is not None
        and (
            worker_critical
            or worker_warning
            or (worker_vitals.get("spo2_pct") is not None and float(worker_vitals["spo2_pct"]) < 95.0)
            or (worker_vitals.get("heart_rate_bpm") is not None and float(worker_vitals["heart_rate_bpm"]) >= 108.0)
            or any(ch in acc_ch for ch in ("heart_rate_bpm", "spo2_pct", "body_temp_c"))
        )
    )
    struct_microseismic = bool(
        (
            any(ch in acc_ch for ch in ("distance_cm", "displacement_mm", "hx711_raw", "strain_hx711"))
            or domain_max.get("structural", 0.0) >= 2.4
            or tilt_triggered
        )
        and (
            "piezo_adc" in acc_ch
            or "piezo_vibration" in acc_ch
            or bool(microseismic_fft and microseismic_fft.get("microfracture_flag"))
        )
    )

    compound_hazards: list[str] = []
    if gas_elevated and physio_stress:
        compound_hazards.append("Cross-domain toxic/flammable gas + miner physiological stress")
    if struct_microseismic:
        compound_hazards.append("Cross-domain roof convergence + microseismic excitation")

    zone_info = estimate_rssi_tunnel_zone(node_id, readings)
    exp = exposure_and_fatigue or _compute_exposure_and_fatigue(readings)
    stel_val = exp.get("stel_15m_pct")
    twa_val = exp.get("twa_8h_pct")
    if (stel_val is not None and stel_val >= 60.0) or (twa_val is not None and twa_val >= 50.0):
        compound_hazards.append(
            f"Cumulative gas exposure burden (15m STEL {stel_val or 0.0:.1f}%, 8h TWA {twa_val or 0.0:.1f}%)"
        )
    if exp.get("heat_fatigue_score", 0.0) >= 48.0:
        compound_hazards.append(
            f"Physiological heat-fatigue load ({exp['heat_fatigue_score']:.1f}/100 • {exp['fatigue_status']})"
        )

    compound_critical = bool(
        worker_critical
        or exp.get("dose_status") == "CRITICAL"
        or exp.get("fatigue_status") == "CRITICAL"
        or (
            gas_elevated
            and worker_vitals is not None
            and (
                (worker_vitals.get("spo2_pct") is not None and float(worker_vitals["spo2_pct"]) < 92.0)
                or (worker_vitals.get("heart_rate_bpm") is not None and float(worker_vitals["heart_rate_bpm"]) >= 125.0)
            )
        )
    )
    compound_warning = bool(not compound_critical and (worker_warning or bool(compound_hazards)))

    hri_status = (
        "CRITICAL"
        if (worker_critical or compound_critical)
        else ("WARNING" if (worker_warning or compound_warning) else ("SAFE" if worker_vitals else "UNAVAILABLE"))
    )

    actions: list[str] = []
    if worker_vitals and (worker_vitals.get("sos_pressed") or worker_vitals.get("fall_detected")):
        rec_cmd = "ACK_SOS_RESCUE_DISPATCHED"
        actions.append("Activate helmet 90dB buzzer + red LED strobe immediately.")
        actions.append(f"Dispatch underground rescue to {zone_info['localized_zone']}.")
    elif hri_status == "CRITICAL":
        rec_cmd = "EVACUATE_BUZZER"
        actions.append("Trigger EVACUATE_BUZZER downlink across tunnel & wearable nodes.")
        actions.append("Follow Dijkstra surface egress route immediately.")
    elif hri_status == "WARNING":
        rec_cmd = "LED_STROBE_WARN"
        actions.append("Issue LED_STROBE_WARN pre-warning and verify miner airway/vitals.")
    else:
        rec_cmd = "NONE"

    if gas_elevated and worker_vitals is not None:
        actions.append("Cross-check CH4/CO/H2S helmet sensors against SpO2 trend.")
    if struct_microseismic:
        actions.append("Inspect roof support struts and piezo microfracture activity.")

    assessment = {
        "available": worker_vitals is not None or bool(compound_hazards),
        "status": hri_status,
        "worker_id": worker_vitals.get("worker_id") if worker_vitals else None,
        "worker_name": worker_vitals.get("worker_name") if worker_vitals else None,
        "helmet_battery_pct": worker_vitals.get("helmet_battery_pct") if worker_vitals else None,
        "vest_link_mode": worker_vitals.get("vest_link_mode") if worker_vitals else None,
        "local_alarm_active": worker_vitals.get("local_alarm_active") if worker_vitals else False,
        "heart_rate_bpm": worker_vitals.get("heart_rate_bpm") if worker_vitals else None,
        "spo2_pct": worker_vitals.get("spo2_pct") if worker_vitals else None,
        "body_temp_c": worker_vitals.get("body_temp_c") if worker_vitals else None,
        "fall_detected": worker_vitals.get("fall_detected") if worker_vitals else False,
        "sos_pressed": worker_vitals.get("sos_pressed") if worker_vitals else False,
        "localized_zone": zone_info["localized_zone"],
        "strongest_anchor": zone_info["strongest_anchor"],
        "anchor_rssi_dbm": zone_info["anchor_rssi_dbm"],
        "lora_snr": zone_info["lora_snr"],
        "stel_15m_pct": exp.get("stel_15m_pct", 0.0),
        "twa_8h_pct": exp.get("twa_8h_pct", 0.0),
        "heat_fatigue_score": exp.get("heat_fatigue_score", 0.0),
        "compound_hazards": compound_hazards,
        "recommended_hri_action": rec_cmd,
        "recommended_actions": actions,
    }
    return assessment, compound_critical, compound_warning


def analyze_telemetry(
    node_id: str,
    readings: dict[str, Any],
    health: dict[str, Any],
    history_records: list[dict[str, Any]],
    peer_latest: dict[str, Any] | None = None,
    thresholds: dict[str, float] | None = None,
    packet_timestamp: datetime | str | None = None,
) -> tuple[float | None, str, dict[str, Any]]:
    """
    Score an incoming packet against baseline history from the same data source
    (live separated from simulated). Returns (anomaly_score, risk_level, explainability).
    """
    thresholds = thresholds or {}
    warn_z = float(thresholds.get("warning_zscore", 3.5))
    crit_z = float(thresholds.get("critical_zscore", 6.0))
    warn_score = float(thresholds.get("warning_anomaly_score", 60.0))
    crit_score = float(thresholds.get("critical_anomaly_score", 80.0))
    sensitivity = float(
        thresholds.get("early_recall_sensitivity", EARLY_RECALL_CONFIG["sensitivity_multiplier"])
    )
    warn_urgency_cutoff = float(
        thresholds.get("precursor_warning_urgency", EARLY_RECALL_CONFIG["precursor_warning_urgency"])
    )
    crit_urgency_cutoff = float(
        thresholds.get("precursor_critical_urgency", EARLY_RECALL_CONFIG["precursor_critical_urgency"])
    )
    warn_thresh_scale = float(
        thresholds.get("warning_threshold_scale", EARLY_RECALL_CONFIG["warning_threshold_scale"])
    )

    sensors_health = health.get("sensors", {})
    current_feats, tilt_triggered = extract_feature_vector(node_id, readings, sensors_health)

    fault_sensors = [
        name for name, info in sensors_health.items() if info.get("status") == "FAULT"
    ]
    offline_sensors = [
        name for name, info in sensors_health.items() if info.get("status") == "SENSOR_OFFLINE"
    ]

    metrics = get_model_metrics()
    training_accuracy = metrics.get("accuracy")

    worker_vitals, worker_critical, worker_warning = _extract_worker_vitals(readings)
    exposure_and_fatigue = _compute_exposure_and_fatigue(
        readings,
        history_records=history_records,
        packet_timestamp=packet_timestamp or readings.get("timestamp"),
    )
    if worker_critical and not current_feats:
        hri_early, _, _ = _evaluate_hri_worker_assessment(
            readings,
            node_id=node_id,
            worker_vitals=worker_vitals,
            worker_critical=True,
            worker_warning=False,
            domain_max={"gas": 0.0, "structural": 0.0, "environment": 0.0},
            precursor_dynamics=_empty_precursor_dynamics(),
            exposure_and_fatigue=exposure_and_fatigue,
        )
        return (
            94.0,
            "CRITICAL",
            {
                "model": MODEL_NAME,
                "model_name": MODEL_NAME,
                "model_version": MODEL_VERSION,
                "training_accuracy": training_accuracy,
                "confidence": 92.0,
                "rf_probability": 0.0,
                "rf_hazard_score": 0.0,
                "rf_predicted_class": "CRITICAL",
                "rf_class_probabilities": {"SAFE": 0.05, "WARNING": 0.10, "CRITICAL": 0.85},
                "anomaly_score": 94.0,
                "fused_risk_score": 94.0,
                "noise_filtered_channels": [],
                "worker_vitals": worker_vitals,
                "hri_worker_assessment": hri_early,
                "exposure_and_fatigue": exposure_and_fatigue,
                "summary": (
                    f"Worker SOS / Fall emergency on Smart Wearable "
                    f"({worker_vitals.get('worker_name') or worker_vitals.get('worker_id') or node_id}) — "
                    "immediate rescue dispatch required."
                ),
                "top_contributors": [],
                "domain_scores": {"gas": 0.0, "structural": 0.0, "environment": 0.0},
                "domain_risk_index": {"gas": 0.0, "structural": 0.0, "environment": 0.0},
                "detector_breakdown": {"isolation_forest": 0.0, "pca_residual": 0.0, "temporal_roc": 0.0},
                "temporal_alerts": ["WORKER_WEARABLE_SOS"],
                "precursor_dynamics": _empty_precursor_dynamics(),
                "cross_node": {"correlated": False, "summary": "Immediate wearable HRI emergency override"},
                "fault_sensors": fault_sensors,
                "offline_sensors": offline_sensors,
                "disclaimer": DISCLAIMER,
            },
        )

    if not current_feats:
        return (
            None,
            "INSUFFICIENT_DATA",
            {
                "model": MODEL_NAME,
                "model_name": MODEL_NAME,
                "model_version": MODEL_VERSION,
                "training_accuracy": training_accuracy,
                "confidence": 0.0,
                "rf_probability": 0.0,
                "rf_hazard_score": 0.0,
                "rf_predicted_class": "SAFE",
                "rf_class_probabilities": {"SAFE": 1.0, "WARNING": 0.0, "CRITICAL": 0.0},
                "anomaly_score": 0.0,
                "fused_risk_score": 0.0,
                "noise_filtered_channels": [],
                "worker_vitals": worker_vitals,
                "hri_worker_assessment": _evaluate_hri_worker_assessment(
                    readings,
                    node_id=node_id,
                    worker_vitals=worker_vitals,
                    worker_critical=False,
                    worker_warning=worker_warning,
                    domain_max={"gas": 0.0, "structural": 0.0, "environment": 0.0},
                    precursor_dynamics=_empty_precursor_dynamics(),
                    exposure_and_fatigue=exposure_and_fatigue,
                )[0],
                "exposure_and_fatigue": exposure_and_fatigue,
                "summary": "No active healthy numeric channels available to score.",
                "top_contributors": [],
                "domain_scores": {"gas": 0.0, "structural": 0.0, "environment": 0.0},
                "domain_risk_index": {"gas": 0.0, "structural": 0.0, "environment": 0.0},
                "detector_breakdown": {
                    "isolation_forest": 0.0,
                    "pca_residual": 0.0,
                    "temporal_roc": 0.0,
                },
                "temporal_alerts": [],
                "precursor_dynamics": _empty_precursor_dynamics(),
                "cross_node": {"correlated": False, "summary": "Insufficient channels"},
                "fault_sensors": fault_sensors,
                "offline_sensors": offline_sensors,
                "disclaimer": DISCLAIMER,
            },
        )

    common_keys = sorted(current_feats.keys())
    matrix_rows: list[list[float]] = []
    per_feature_history: dict[str, list[float]] = {k: [] for k in common_keys}

    for rec in history_records:
        hist_feats, _ = extract_feature_vector(
            node_id,
            rec.get("readings", {}),
            rec.get("health", {}).get("sensors", {}),
        )
        if all(k in hist_feats for k in common_keys):
            matrix_rows.append([hist_feats[k] for k in common_keys])
        for k in common_keys:
            if k in hist_feats:
                per_feature_history[k].append(hist_feats[k])

    if len(matrix_rows) < MIN_BASELINE_SAMPLES:
        if worker_critical:
            hri_warmup, _, _ = _evaluate_hri_worker_assessment(
                readings,
                node_id=node_id,
                worker_vitals=worker_vitals,
                worker_critical=True,
                worker_warning=False,
                domain_max={"gas": 0.0, "structural": 0.0, "environment": 0.0},
                precursor_dynamics=_empty_precursor_dynamics(),
                exposure_and_fatigue=exposure_and_fatigue,
            )
            return (
                92.0,
                "CRITICAL",
                {
                    "model": MODEL_NAME,
                    "model_name": MODEL_NAME,
                    "model_version": MODEL_VERSION,
                    "training_accuracy": training_accuracy,
                    "confidence": 90.0,
                    "rf_probability": 0.0,
                    "rf_hazard_score": 0.0,
                    "rf_predicted_class": "CRITICAL",
                    "rf_class_probabilities": {"SAFE": 0.05, "WARNING": 0.10, "CRITICAL": 0.85},
                    "anomaly_score": 92.0,
                    "fused_risk_score": 92.0,
                    "noise_filtered_channels": [],
                    "worker_vitals": worker_vitals,
                    "hri_worker_assessment": hri_warmup,
                    "exposure_and_fatigue": exposure_and_fatigue,
                    "summary": (
                        f"Worker SOS / Fall alert on Smart Wearable (HR={worker_vitals['heart_rate_bpm'] or '--'} BPM, "
                        f"SpO2={worker_vitals['spo2_pct'] or '--'}%) — immediate mine rescue dispatch required."
                    ),
                    "top_contributors": [],
                    "domain_scores": {"gas": 0.0, "structural": 0.0, "environment": 0.0},
                    "domain_risk_index": {"gas": 0.0, "structural": 0.0, "environment": 0.0},
                    "detector_breakdown": {"isolation_forest": 0.0, "pca_residual": 0.0, "temporal_roc": 0.0},
                    "temporal_alerts": ["WORKER_WEARABLE_SOS"],
                    "precursor_dynamics": _empty_precursor_dynamics(),
                    "cross_node": {"correlated": False, "summary": "Immediate wearable emergency override"},
                    "fault_sensors": fault_sensors,
                    "offline_sensors": offline_sensors,
                    "baseline_samples": len(matrix_rows),
                    "disclaimer": DISCLAIMER,
                },
            )
        warmup_conf = round((len(matrix_rows) / MIN_BASELINE_SAMPLES) * 35.0, 1)
        hri_idle, hri_warm_crit, hri_warm_warn = _evaluate_hri_worker_assessment(
            readings,
            node_id=node_id,
            worker_vitals=worker_vitals,
            worker_critical=False,
            worker_warning=worker_warning,
            domain_max={"gas": 0.0, "structural": 0.0, "environment": 0.0},
            precursor_dynamics=_empty_precursor_dynamics(),
            exposure_and_fatigue=exposure_and_fatigue,
        )
        if hri_warm_crit or hri_warm_warn:
            warm_risk = "CRITICAL" if hri_warm_crit else "WARNING"
            warm_score = 88.0 if hri_warm_crit else 68.0
            return (
                warm_score,
                warm_risk,
                {
                    "model": MODEL_NAME,
                    "model_name": MODEL_NAME,
                    "model_version": MODEL_VERSION,
                    "training_accuracy": training_accuracy,
                    "confidence": max(75.0, warmup_conf),
                    "rf_probability": 0.0,
                    "rf_hazard_score": 0.0,
                    "rf_predicted_class": warm_risk,
                    "rf_class_probabilities": {"SAFE": 0.1, "WARNING": 0.45, "CRITICAL": 0.45},
                    "anomaly_score": warm_score,
                    "fused_risk_score": warm_score,
                    "noise_filtered_channels": [],
                    "worker_vitals": worker_vitals,
                    "hri_worker_assessment": hri_idle,
                    "exposure_and_fatigue": exposure_and_fatigue,
                    "summary": "; ".join(hri_idle.get("compound_hazards") or []) or "Wearable HRI & cumulative exposure alert.",
                    "top_contributors": [],
                    "domain_scores": {"gas": 0.0, "structural": 0.0, "environment": 0.0},
                    "domain_risk_index": {"gas": 0.0, "structural": 0.0, "environment": 0.0},
                    "detector_breakdown": {"isolation_forest": 0.0, "pca_residual": 0.0, "temporal_roc": 0.0},
                    "temporal_alerts": ["CUMULATIVE_EXPOSURE_OR_FATIGUE"],
                    "precursor_dynamics": _empty_precursor_dynamics(),
                    "cross_node": {"correlated": False, "summary": "Cross-domain HRI dose escalation"},
                    "fault_sensors": fault_sensors,
                    "offline_sensors": offline_sensors,
                    "baseline_samples": len(matrix_rows),
                    "disclaimer": DISCLAIMER,
                },
            )
        return (
            None,
            "INSUFFICIENT_DATA",
            {
                "model": MODEL_NAME,
                "model_name": MODEL_NAME,
                "model_version": MODEL_VERSION,
                "training_accuracy": training_accuracy,
                "confidence": warmup_conf,
                "rf_probability": 0.0,
                "rf_hazard_score": 0.0,
                "rf_predicted_class": "SAFE",
                "rf_class_probabilities": {"SAFE": 1.0, "WARNING": 0.0, "CRITICAL": 0.0},
                "anomaly_score": 0.0,
                "fused_risk_score": 0.0,
                "noise_filtered_channels": [],
                "worker_vitals": worker_vitals,
                "hri_worker_assessment": hri_idle,
                "exposure_and_fatigue": exposure_and_fatigue,
                "summary": f"Collecting baseline history ({len(matrix_rows)}/{MIN_BASELINE_SAMPLES} samples).",
                "top_contributors": [],
                "domain_scores": {"gas": 0.0, "structural": 0.0, "environment": 0.0},
                "domain_risk_index": {"gas": 0.0, "structural": 0.0, "environment": 0.0},
                "detector_breakdown": {
                    "isolation_forest": 0.0,
                    "pca_residual": 0.0,
                    "temporal_roc": 0.0,
                },
                "temporal_alerts": [],
                "precursor_dynamics": _empty_precursor_dynamics(),
                "cross_node": {"correlated": False, "summary": "Baseline warming up"},
                "fault_sensors": fault_sensors,
                "offline_sensors": offline_sensors,
                "disclaimer": DISCLAIMER,
            },
        )

    denoised_feats, noise_filtered_channels = _denoise_features(
        current_feats, per_feature_history, tilt_triggered
    )

    X_train = np.asarray(matrix_rows, dtype=float)
    x_curr = np.asarray([denoised_feats[k] for k in common_keys], dtype=float)

    iso_score = _isolation_forest_score(X_train, x_curr)
    pca_score = _pca_correlation_residual_score(X_train, x_curr)
    roc_score, temporal_notes = _temporal_rate_score(denoised_feats, per_feature_history)
    rf_out = _score_random_forest(denoised_feats, per_feature_history)
    cross_sensor_features = _extract_cross_sensor_features(denoised_feats, per_feature_history)
    rolling_temporal_features = _extract_rolling_temporal_features(denoised_feats, per_feature_history)
    precursor_dynamics = _extract_precursor_dynamics(
        denoised_feats=denoised_feats,
        history_records=history_records,
        health_sensors=sensors_health,
        packet_timestamp=packet_timestamp or readings.get("timestamp"),
        thresholds=thresholds,
        raw_readings=readings,
    )

    contributors: list[dict[str, Any]] = []
    domain_max: dict[str, float] = {"gas": 0.0, "structural": 0.0, "environment": 0.0}

    for k in common_keys:
        val = denoised_feats[k]
        z, median = _robust_z_score(val, per_feature_history[k], noise_floor=_CHANNEL_NOISE_FLOORS.get(k, 0.0))
        label, domain = FEATURE_LABELS.get(k, (k, "environment"))
        if z is None:
            abs_z = 5.0
            reason = f"{label} shifted from constant baseline ({val:.2f} vs {median:.2f})"
        else:
            abs_z = abs(z)
            direction = "above" if z >= 0 else "below"
            reason = f"{label} is {abs_z:.1f}σ {direction} baseline ({val:.2f} vs median {median:.2f})"

        domain_max[domain] = max(domain_max[domain], abs_z)
        contributors.append({
            "feature": k,
            "label": label,
            "domain": domain,
            "value": round(val, 3),
            "baseline_median": round(median, 3),
            "z_score": round(z, 2) if z is not None else None,
            "abs_z": round(abs_z, 2),
            "summary": reason,
        })

    if tilt_triggered:
        domain_max["structural"] = max(domain_max["structural"], 6.5)
        contributors.append({
            "feature": "sw520d_tilt",
            "label": "SW-520D Tilt Switch",
            "domain": "structural",
            "value": 1.0,
            "baseline_median": 0.0,
            "z_score": None,
            "abs_z": 6.5,
            "summary": "SW-520D mechanical tilt switch triggered",
        })

    contributors.sort(key=lambda c: c["abs_z"], reverse=True)
    max_z = contributors[0]["abs_z"] if contributors else 0.0

    z_component = min(100.0, (max_z / crit_z) * 85.0)
    ensemble_raw = 0.40 * iso_score + 0.20 * pca_score + 0.15 * roc_score + 0.25 * z_component
    unsupervised_score = round(min(100.0, max(z_component, ensemble_raw)), 2)

    if rf_out["available"]:
        rf_hazard_score = float(rf_out["rf_hazard_score"])
        fused_risk_score = round(
            min(100.0, 0.42 * rf_hazard_score + 0.58 * unsupervised_score), 2
        )
    else:
        fused_risk_score = unsupervised_score

    # Early-recall precursor calibration: boost hazard score when sustained 5m/15m slope+accel lead is active
    precursor_urgency = float(precursor_dynamics.get("overall_urgency", 0.0))
    precursor_active = bool(precursor_dynamics.get("precursor_active", False))
    early_drift_z = float(EARLY_RECALL_CONFIG["multi_domain_drift_z"])
    early_drift_channels = sum(1 for c in contributors if c["abs_z"] >= early_drift_z)
    precursor_boost = 0.0
    if precursor_active or precursor_urgency >= 0.42:
        precursor_boost = min(
            float(EARLY_RECALL_CONFIG["warning_score_boost_max"]),
            precursor_urgency * 26.0 * sensitivity,
        )
    elif early_drift_channels >= 2 and precursor_urgency >= 0.25:
        precursor_boost = min(14.0, precursor_urgency * 18.0 * sensitivity)

    if precursor_boost > 0.0:
        unsupervised_score = round(min(100.0, max(unsupervised_score, unsupervised_score + precursor_boost * 0.75)), 2)
        fused_risk_score = round(min(100.0, max(fused_risk_score, fused_risk_score + precursor_boost)), 2)
        if precursor_dynamics.get("accelerating_channels"):
            temporal_notes = [
                *temporal_notes,
                f"PRECURSOR_ACCELERATION ({', '.join(precursor_dynamics['accelerating_channels'][:3])})",
            ][:4]

    domain_risk_index = {
        k: round(min(100.0, (v / crit_z) * 90.0), 1) for k, v in domain_max.items()
    }

    cross_correlated = False
    cross_summary = "Single-node observation (peer not elevated)"
    if peer_latest:
        peer_risk = peer_latest.get("risk_level")
        peer_mq2 = _to_float(peer_latest.get("readings", {}).get("mq2_adc"))
        curr_mq2 = denoised_feats.get("mq2_adc")
        if peer_risk in ("WARNING", "CRITICAL") and max_z >= warn_z:
            cross_correlated = True
            cross_summary = f"Multi-node anomaly: peer {peer_latest.get('node_id')} is also {peer_risk}"
        elif peer_mq2 is not None and curr_mq2 is not None and domain_max["gas"] >= warn_z and peer_mq2 > 1400:
            cross_correlated = True
            cross_summary = "Cross-node gas elevation detected across Node 1 & Node 2 MQ-2 channels"

    if worker_critical:
        fused_risk_score = max(fused_risk_score, 90.0)
    elif worker_warning:
        fused_risk_score = max(fused_risk_score, 66.0)

    elevated_domains = sum(1 for val in domain_max.values() if val >= warn_z)
    effective_warn_score = warn_score * warn_thresh_scale if (precursor_urgency >= 0.35 or early_drift_channels >= 2) else warn_score
    if (
        worker_critical
        or max_z >= crit_z
        or fused_risk_score >= crit_score
        or unsupervised_score >= crit_score
        or (rf_out["available"] and rf_out["rf_predicted_class"] == "CRITICAL" and rf_out["rf_class_probabilities"]["CRITICAL"] >= 0.70 and max_z >= warn_z)
        or (elevated_domains >= 2 and max_z >= warn_z)
        or (cross_correlated and fused_risk_score >= warn_score)
        or (
            precursor_active
            and precursor_urgency >= crit_urgency_cutoff
            and fused_risk_score >= warn_score
            and (len(precursor_dynamics.get("accelerating_channels", [])) >= 2 or max_z >= warn_z)
        )
    ):
        risk_level = "CRITICAL"
    elif (
        worker_warning
        or max_z >= warn_z
        or fused_risk_score >= effective_warn_score
        or unsupervised_score >= effective_warn_score
        or (precursor_active and precursor_urgency >= warn_urgency_cutoff)
        or tilt_triggered
        or fault_sensors
    ):
        risk_level = "WARNING"
    else:
        risk_level = "SAFE"

    if risk_level == "SAFE":
        if noise_filtered_channels:
            headline = (
                f"Single-frame ADC spike smoothed on {', '.join(noise_filtered_channels)}; "
                "all channels within envelope."
            )
        else:
            headline = "All active channels within learned baseline envelope."
    elif worker_critical and worker_vitals is not None:
        headline = (
            f"Worker SOS / Fall alert on Smart Wearable (HR={worker_vitals['heart_rate_bpm'] or '--'} BPM, "
            f"SpO2={worker_vitals['spo2_pct'] or '--'}%) — immediate mine rescue dispatch required."
        )
    elif precursor_dynamics.get("pre_threshold_lead") and max_z < warn_z:
        headline = str(precursor_dynamics.get("summary") or "Early precursor acceleration detected.")
    else:
        top_reason = contributors[0]["summary"] if contributors else "Sensor fault detected"
        if fault_sensors and max_z < warn_z:
            headline = f"Sensor fault detected on {', '.join(fault_sensors)}."
        else:
            headline = top_reason

    sample_factor = min(1.0, len(matrix_rows) / 30.0)
    total_tracked = max(1, len(sensors_health) - len(offline_sensors))
    healthy_ratio = max(0.2, 1.0 - (len(fault_sensors) / total_tracked))
    scores_for_spread = [iso_score, pca_score, z_component]
    if rf_out["available"]:
        scores_for_spread.append(float(rf_out["rf_hazard_score"]))
    detector_spread = float(np.std(scores_for_spread))
    agreement_factor = max(0.55, 1.0 - (detector_spread / 100.0))
    confidence_pct = round(
        min(99.5, max(35.0, 100.0 * (0.45 * sample_factor + 0.30 * healthy_ratio + 0.25 * agreement_factor))),
        1,
    )

    feature_attributions = _compute_feature_attributions(
        _load_rf_bundle(),
        rf_out,
        common_keys,
        denoised_feats,
        per_feature_history,
        contributors,
    )
    piezo_window = per_feature_history.get("piezo_adc", [])
    if "piezo_adc" in denoised_feats:
        piezo_window = [*piezo_window, denoised_feats["piezo_adc"]]
    microseismic_fft = analyze_piezo_fft(piezo_window)

    hri_assessment, hri_compound_critical, hri_compound_warning = _evaluate_hri_worker_assessment(
        readings,
        node_id=node_id,
        worker_vitals=worker_vitals,
        worker_critical=worker_critical,
        worker_warning=worker_warning,
        domain_max=domain_max,
        precursor_dynamics=precursor_dynamics,
        microseismic_fft=microseismic_fft,
        tilt_triggered=tilt_triggered,
        exposure_and_fatigue=exposure_and_fatigue,
    )
    if hri_compound_critical:
        fused_risk_score = max(fused_risk_score, 90.0)
        risk_level = "CRITICAL"
    elif hri_compound_warning and risk_level == "SAFE":
        fused_risk_score = max(fused_risk_score, 66.0)
        risk_level = "WARNING"

    explainability = {
        "model": MODEL_NAME,
        "model_name": MODEL_NAME,
        "model_version": MODEL_VERSION,
        "training_accuracy": training_accuracy,
        "model_is_synthetic": "synthetic" in str(metrics.get("data_source", "")).lower(),
        "training_data_source": metrics.get("data_source", "synthetic_10ch_uci_calibrated_v3"),
        "training_accuracy_note": (
            "Synthetic 10-channel fit only (calibrated to UCI priors; not field-validated mine accuracy)."
        ),
        "confidence": confidence_pct,
        "rf_probability": rf_out["rf_probability"],
        "rf_hazard_score": round(float(rf_out["rf_hazard_score"]), 1),
        "rf_predicted_class": rf_out["rf_predicted_class"],
        "rf_class_probabilities": rf_out["rf_class_probabilities"],
        "calibration_method": rf_out.get("calibration_method", "temperature_balanced_rf"),
        "cross_sensor_features": cross_sensor_features,
        "rolling_temporal_features": rolling_temporal_features,
        "precursor_dynamics": precursor_dynamics,
        "hri_worker_assessment": hri_assessment,
        "exposure_and_fatigue": exposure_and_fatigue,
        "anomaly_score": unsupervised_score,
        "fused_risk_score": fused_risk_score,
        "noise_filtered_channels": noise_filtered_channels,
        "feature_attributions": feature_attributions,
        "microseismic_fft": microseismic_fft,
        "worker_vitals": worker_vitals,
        "summary": headline,
        "top_contributors": contributors[:4],
        "domain_scores": {k: round(v, 2) for k, v in domain_max.items()},
        "domain_risk_index": domain_risk_index,
        "detector_breakdown": {
            "isolation_forest": round(iso_score, 1),
            "pca_residual": round(pca_score, 1),
            "temporal_roc": round(roc_score, 1),
        },
        "temporal_alerts": temporal_notes,
        "cross_node": {
            "correlated": cross_correlated,
            "summary": cross_summary,
        },
        "fault_sensors": fault_sensors,
        "offline_sensors": offline_sensors,
        "baseline_samples": len(matrix_rows),
        "disclaimer": DISCLAIMER,
    }
    return fused_risk_score, risk_level, explainability
