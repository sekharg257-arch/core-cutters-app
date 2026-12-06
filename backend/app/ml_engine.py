"""Hybrid ML anomaly engine: signal denoising, supervised Random Forest + IsolationForest/PCA/Z."""

from functools import lru_cache
import json
import math
from pathlib import Path
from typing import Any

import joblib
import numpy as np

from .forecaster import analyze_piezo_fft
from .rf_forest import predict_forest_proba


MIN_BASELINE_SAMPLES = 10
MODEL_NAME = "Hybrid RF + IsolationForest"
MODEL_VERSION = "3.0.0"
DISCLAIMER = "Early-warning anomaly indicator only; does not predict exact mine-collapse timing."
ARTIFACTS_DIR = Path(__file__).resolve().parent / "artifacts"


@lru_cache(maxsize=1)
def _load_rf_bundle() -> dict[str, Any] | None:
    model_path = ARTIFACTS_DIR / "rf_mine_model.joblib"
    if not model_path.is_file():
        return None
    try:
        return joblib.load(model_path)
    except Exception:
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

FEATURE_LABELS: dict[str, tuple[str, str]] = {
    "mq4_adc": ("MQ-4 Methane ADC", "gas"),
    "mq135_adc": ("MQ-135 Air Quality ADC", "gas"),
    "mq2_adc": ("MQ-2 Flammable/Smoke ADC", "gas"),
    "temp_c": ("DHT11 Temperature (C)", "environment"),
    "humidity_pct": ("DHT11 Humidity (%)", "environment"),
    "piezo_adc": ("Piezo Vibration ADC", "structural"),
    "hx711_raw": ("HX711 Load/Strain Raw", "structural"),
    "distance_cm": ("Ultrasonic Displacement (cm)", "structural"),
    "accel_mag": ("MPU6050 Acceleration Magnitude (g)", "structural"),
    "gyro_mag": ("MPU6050 Gyroscope Magnitude (dps)", "structural"),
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

    return features, tilt_triggered


def _robust_z_score(value: float, history_vals: list[float]) -> tuple[float | None, float]:
    arr = np.asarray(history_vals, dtype=float)
    median = float(np.median(arr))
    mad = float(np.median(np.abs(arr - median)))
    std = float(np.std(arr))
    if mad > 1e-6:
        # Prevent small-sample MAD collapse from causing false spikes on nominal variance.
        effective_sigma = max(mad / 0.6745, 0.65 * std)
        return (value - median) / effective_sigma, median
    if std > 1e-6:
        return (value - float(np.mean(arr))) / std, median
    if abs(value - median) <= 1e-6:
        return 0.0, median
    return None, median


def _temporal_rate_score(
    current_feats: dict[str, float],
    per_feature_history: dict[str, list[float]],
) -> tuple[float, list[str]]:
    """Detect sudden step-changes compared to recent step-to-step deltas."""
    max_delta_z = 0.0
    rapid_notes: list[str] = []
    for k, val in current_feats.items():
        hist = per_feature_history.get(k, [])
        if len(hist) < 4:
            continue
        diffs = np.abs(np.diff(np.asarray(hist[-12:], dtype=float)))
        curr_diff = abs(val - hist[-1])
        med_diff = float(np.median(diffs))
        mad_diff = float(np.median(np.abs(diffs - med_diff)))
        scale = max(mad_diff * 1.4826, float(np.std(diffs)), 1e-6)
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
    w_hr = _to_float(readings.get("worker_hr_bpm"))
    w_spo2 = _to_float(readings.get("worker_spo2_pct"))
    w_temp = _to_float(readings.get("worker_body_temp_c"))
    w_fall = bool(readings.get("worker_fall_detected", False))
    w_sos = bool(readings.get("worker_sos_active", False))
    if not (any(v is not None for v in (w_hr, w_spo2, w_temp)) or w_fall or w_sos):
        return None, False, False

    worker_critical = bool(
        w_sos
        or w_fall
        or (w_spo2 is not None and w_spo2 < 90.0)
        or (w_hr is not None and w_hr >= 145.0)
    )
    worker_warning = bool(
        not worker_critical
        and ((w_spo2 is not None and w_spo2 < 94.0) or (w_hr is not None and w_hr >= 115.0))
    )
    vitals = {
        "heart_rate_bpm": w_hr,
        "spo2_pct": w_spo2,
        "body_temp_c": w_temp,
        "fall_detected": w_fall,
        "sos_active": w_sos,
        "status": "CRITICAL" if worker_critical else ("WARNING" if worker_warning else "SAFE"),
    }
    return vitals, worker_critical, worker_warning


def analyze_telemetry(
    node_id: str,
    readings: dict[str, Any],
    health: dict[str, Any],
    history_records: list[dict[str, Any]],
    peer_latest: dict[str, Any] | None = None,
    thresholds: dict[str, float] | None = None,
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

    worker_vitals, worker_critical, worker_warning = _extract_worker_vitals(readings)

    if len(matrix_rows) < MIN_BASELINE_SAMPLES:
        if worker_critical:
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
                    "summary": (
                        f"Worker SOS / Fall alert on Smart Wearable (HR={worker_vitals['heart_rate_bpm'] or '--'} BPM, "
                        f"SpO2={worker_vitals['spo2_pct'] or '--'}%) — immediate mine rescue dispatch required."
                    ),
                    "top_contributors": [],
                    "domain_scores": {"gas": 0.0, "structural": 0.0, "environment": 0.0},
                    "domain_risk_index": {"gas": 0.0, "structural": 0.0, "environment": 0.0},
                    "detector_breakdown": {"isolation_forest": 0.0, "pca_residual": 0.0, "temporal_roc": 0.0},
                    "temporal_alerts": ["WORKER_WEARABLE_SOS"],
                    "cross_node": {"correlated": False, "summary": "Immediate wearable emergency override"},
                    "fault_sensors": fault_sensors,
                    "offline_sensors": offline_sensors,
                    "baseline_samples": len(matrix_rows),
                    "disclaimer": DISCLAIMER,
                },
            )
        warmup_conf = round((len(matrix_rows) / MIN_BASELINE_SAMPLES) * 35.0, 1)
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

    contributors: list[dict[str, Any]] = []
    domain_max: dict[str, float] = {"gas": 0.0, "structural": 0.0, "environment": 0.0}

    for k in common_keys:
        val = denoised_feats[k]
        z, median = _robust_z_score(val, per_feature_history[k])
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
    if (
        worker_critical
        or max_z >= crit_z
        or fused_risk_score >= crit_score
        or unsupervised_score >= crit_score
        or (rf_out["available"] and rf_out["rf_predicted_class"] == "CRITICAL" and rf_out["rf_class_probabilities"]["CRITICAL"] >= 0.70 and max_z >= warn_z)
        or (elevated_domains >= 2 and max_z >= warn_z)
        or (cross_correlated and fused_risk_score >= warn_score)
    ):
        risk_level = "CRITICAL"
    elif (
        worker_warning
        or max_z >= warn_z
        or fused_risk_score >= warn_score
        or unsupervised_score >= warn_score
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

    explainability = {
        "model": MODEL_NAME,
        "model_name": MODEL_NAME,
        "model_version": MODEL_VERSION,
        "training_accuracy": training_accuracy,
        "confidence": confidence_pct,
        "rf_probability": rf_out["rf_probability"],
        "rf_hazard_score": round(float(rf_out["rf_hazard_score"]), 1),
        "rf_predicted_class": rf_out["rf_predicted_class"],
        "rf_class_probabilities": rf_out["rf_class_probabilities"],
        "calibration_method": rf_out.get("calibration_method", "temperature_balanced_rf"),
        "cross_sensor_features": cross_sensor_features,
        "rolling_temporal_features": rolling_temporal_features,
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
