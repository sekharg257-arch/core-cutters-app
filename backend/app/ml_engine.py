"""Multi-sensor anomaly ensemble, temporal rate-of-change, cross-node fusion, and explainability."""

import math
from typing import Any

import numpy as np


MIN_BASELINE_SAMPLES = 10
MODEL_NAME = "CoreCutters Multi-Detector Ensemble (IsolationForest + PCA + Temporal Z)"
MODEL_VERSION = "2.1.0"
DISCLAIMER = "Early-warning anomaly indicator only; does not predict exact mine-collapse timing."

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

    if not current_feats:
        return (
            None,
            "INSUFFICIENT_DATA",
            {
                "model": MODEL_NAME,
                "model_name": MODEL_NAME,
                "model_version": MODEL_VERSION,
                "confidence": 0.0,
                "summary": "No active healthy numeric channels available to score.",
                "top_contributors": [],
                "domain_scores": {"gas": 0.0, "structural": 0.0, "environment": 0.0},
                "domain_risk_index": {"gas": 0.0, "structural": 0.0, "environment": 0.0},
                "detector_breakdown": {"isolation_forest": 0.0, "pca_residual": 0.0, "temporal_roc": 0.0},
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

    if len(matrix_rows) < MIN_BASELINE_SAMPLES:
        warmup_conf = round((len(matrix_rows) / MIN_BASELINE_SAMPLES) * 35.0, 1)
        return (
            None,
            "INSUFFICIENT_DATA",
            {
                "model": MODEL_NAME,
                "model_name": MODEL_NAME,
                "model_version": MODEL_VERSION,
                "confidence": warmup_conf,
                "summary": f"Collecting baseline history ({len(matrix_rows)}/{MIN_BASELINE_SAMPLES} samples).",
                "top_contributors": [],
                "domain_scores": {"gas": 0.0, "structural": 0.0, "environment": 0.0},
                "domain_risk_index": {"gas": 0.0, "structural": 0.0, "environment": 0.0},
                "detector_breakdown": {"isolation_forest": 0.0, "pca_residual": 0.0, "temporal_roc": 0.0},
                "temporal_alerts": [],
                "cross_node": {"correlated": False, "summary": "Baseline warming up"},
                "fault_sensors": fault_sensors,
                "offline_sensors": offline_sensors,
                "disclaimer": DISCLAIMER,
            },
        )

    X_train = np.asarray(matrix_rows, dtype=float)
    x_curr = np.asarray([current_feats[k] for k in common_keys], dtype=float)

    iso_score = _isolation_forest_score(X_train, x_curr)
    pca_score = _pca_correlation_residual_score(X_train, x_curr)
    roc_score, temporal_notes = _temporal_rate_score(current_feats, per_feature_history)

    contributors: list[dict[str, Any]] = []
    domain_max: dict[str, float] = {"gas": 0.0, "structural": 0.0, "environment": 0.0}

    for k in common_keys:
        val = current_feats[k]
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
    combined_score = round(min(100.0, max(z_component, ensemble_raw)), 2)

    domain_risk_index = {
        k: round(min(100.0, (v / crit_z) * 90.0), 1) for k, v in domain_max.items()
    }

    cross_correlated = False
    cross_summary = "Single-node observation (peer not elevated)"
    if peer_latest:
        peer_risk = peer_latest.get("risk_level")
        peer_mq2 = _to_float(peer_latest.get("readings", {}).get("mq2_adc"))
        curr_mq2 = current_feats.get("mq2_adc")
        if peer_risk in ("WARNING", "CRITICAL") and max_z >= warn_z:
            cross_correlated = True
            cross_summary = f"Multi-node anomaly: peer {peer_latest.get('node_id')} is also {peer_risk}"
        elif peer_mq2 is not None and curr_mq2 is not None and domain_max["gas"] >= warn_z and peer_mq2 > 1400:
            cross_correlated = True
            cross_summary = "Cross-node gas elevation detected across Node 1 & Node 2 MQ-2 channels"

    elevated_domains = sum(1 for val in domain_max.values() if val >= warn_z)
    if (
        max_z >= crit_z
        or combined_score >= crit_score
        or (elevated_domains >= 2 and max_z >= warn_z)
        or (cross_correlated and combined_score >= warn_score)
    ):
        risk_level = "CRITICAL"
    elif max_z >= warn_z or combined_score >= warn_score or tilt_triggered or fault_sensors:
        risk_level = "WARNING"
    else:
        risk_level = "SAFE"

    if risk_level == "SAFE":
        headline = "All active channels within learned baseline envelope."
    else:
        top_reason = contributors[0]["summary"] if contributors else "Sensor fault detected"
        if fault_sensors and max_z < warn_z:
            headline = f"Sensor fault detected on {', '.join(fault_sensors)}."
        else:
            headline = top_reason

    sample_factor = min(1.0, len(matrix_rows) / 30.0)
    total_tracked = max(1, len(sensors_health) - len(offline_sensors))
    healthy_ratio = max(0.2, 1.0 - (len(fault_sensors) / total_tracked))
    detector_spread = float(np.std([iso_score, pca_score, z_component]))
    agreement_factor = max(0.55, 1.0 - (detector_spread / 100.0))
    confidence_pct = round(min(99.5, max(35.0, 100.0 * (0.5 * sample_factor + 0.3 * healthy_ratio + 0.2 * agreement_factor))), 1)

    explainability = {
        "model": MODEL_NAME,
        "model_name": MODEL_NAME,
        "model_version": MODEL_VERSION,
        "confidence": confidence_pct,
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
    return combined_score, risk_level, explainability
