"""15-minute predictive forecasting, conformal bounds, Fukuzono 1/v physics, and piezo FFT."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
import math
from typing import Any

import numpy as np


FORECAST_HORIZON_STEPS = (3, 6, 9, 12, 15)  # minutes ahead


def _parse_ts(ts: Any) -> datetime:
    if isinstance(ts, datetime):
        return ts if ts.tzinfo else ts.replace(tzinfo=timezone.utc)
    if isinstance(ts, str):
        dt = datetime.fromisoformat(ts.replace("Z", "+00:00"))
        return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)
    return datetime.now(timezone.utc)


def _linear_slope(t_min: np.ndarray, vals: np.ndarray) -> float:
    if len(t_min) < 2 or float(np.ptp(t_min)) < 1e-6:
        return 0.0
    t_c = t_min - np.mean(t_min)
    denom = float(np.sum(t_c * t_c))
    if denom <= 1e-9:
        return 0.0
    return float(np.sum(t_c * (vals - np.mean(vals))) / denom)


def compute_rolling_kinematics(
    timestamps_min: np.ndarray,
    values: np.ndarray,
) -> dict[str, float]:
    """Compute rolling 1m, 5m, 15m velocity and acceleration (units/min, units/min^2)."""
    if len(values) < 2:
        return {"vel_1m": 0.0, "vel_5m": 0.0, "vel_15m": 0.0, "accel_per_min2": 0.0}

    t_end = float(timestamps_min[-1])
    vels: dict[str, float] = {}
    for label, win in (("vel_1m", 1.0), ("vel_5m", 5.0), ("vel_15m", 15.0)):
        mask = timestamps_min >= (t_end - win)
        if int(np.sum(mask)) >= 2:
            vels[label] = round(_linear_slope(timestamps_min[mask], values[mask]), 4)
        else:
            vels[label] = round(_linear_slope(timestamps_min[-min(4, len(values)):], values[-min(4, len(values)):]), 4)

    # Acceleration from early-half velocity vs recent-half velocity
    mid = max(2, len(values) // 2)
    v_early = _linear_slope(timestamps_min[:mid], values[:mid])
    v_late = _linear_slope(timestamps_min[mid - 1:], values[mid - 1:])
    dt_span = max(0.25, (float(timestamps_min[-1]) - float(timestamps_min[0])) * 0.5)
    accel = (v_late - v_early) / dt_span
    return {
        **vels,
        "accel_per_min2": round(float(accel), 4),
    }


def estimate_fukuzono_time_to_critical(
    timestamps_min: np.ndarray,
    values: np.ndarray,
    direction: str = "decreasing",
) -> float | None:
    """
    Inverse-Velocity (Fukuzono) Time-of-Failure estimation (1/v linear extrapolation).
    direction='decreasing' for roof sag (distance_cm dropping),
    direction='increasing' for load-cell strain (hx711_raw rising).
    """
    if len(values) < 6:
        return None

    # Compute local segment velocities in sliding sub-windows
    win = max(2, len(values) // 4)
    inv_v_pts: list[tuple[float, float]] = []
    for end_idx in range(win, len(values) + 1):
        start_idx = max(0, end_idx - win)
        slope = _linear_slope(timestamps_min[start_idx:end_idx], values[start_idx:end_idx])
        signed_v = -slope if direction == "decreasing" else slope
        if signed_v > 1e-3:
            inv_v_pts.append((float(timestamps_min[end_idx - 1]), 1.0 / signed_v))

    if len(inv_v_pts) < 3:
        return None

    t_arr = np.asarray([p[0] for p in inv_v_pts], dtype=float)
    inv_v = np.asarray([p[1] for p in inv_v_pts], dtype=float)

    # Accelerating deformation means 1/v is trending downward (slope < 0)
    m = _linear_slope(t_arr, inv_v)
    if m >= -1e-4:
        return None

    curr_inv_v = float(inv_v[-1])
    t_fail_delta = -curr_inv_v / m
    if not math.isfinite(t_fail_delta) or t_fail_delta <= 0:
        return None
    return round(min(240.0, max(0.5, t_fail_delta)), 1)


def _conformal_quantile(residuals: np.ndarray, alpha: float = 0.05) -> float:
    if len(residuals) == 0:
        return 5.0
    n = len(residuals)
    q_level = min(1.0, math.ceil((1.0 - alpha) * (n + 1)) / n)
    return float(np.quantile(np.abs(residuals), q_level))


def generate_node_forecast(records: list[dict[str, Any]]) -> dict[str, Any]:
    """Forecast next 15 minutes of anomaly score & key channels with 95% conformal bounds."""
    if len(records) < 4:
        return {
            "available": False,
            "reason": "Need at least 4 telemetry packets to generate 15-minute forecast.",
            "points": [],
            "velocities": {},
            "estimated_time_to_critical_min": None,
            "fukuzono_driver": None,
        }

    t0 = _parse_ts(records[0]["timestamp"])
    ts_list = [_parse_ts(r["timestamp"]) for r in records]
    t_min = np.asarray([(ts - t0).total_seconds() / 60.0 for ts in ts_list], dtype=float)
    # Handle identical timestamps cleanly by spacing 2.5s
    if float(np.ptp(t_min)) < 1e-4:
        t_min = np.arange(len(records), dtype=float) * (2.5 / 60.0)

    scores = np.asarray(
        [float(r["anomaly_score"]) if r.get("anomaly_score") is not None else 0.0 for r in records],
        dtype=float,
    )
    score_kin = compute_rolling_kinematics(t_min, scores)
    score_slope = _linear_slope(t_min[-min(12, len(t_min)):], scores[-min(12, len(scores)):])
    # Empirical residuals from linear trend
    fitted = float(scores[-1]) + score_slope * (t_min - float(t_min[-1]))
    conformal_radius = max(3.5, _conformal_quantile(scores - fitted, alpha=0.05))

    # Forecast key sensor channels
    channel_specs = (
        ("mq4_adc", (0.0, 4095.0)),
        ("mq2_adc", (0.0, 4095.0)),
        ("distance_cm", (2.0, 450.0)),
        ("hx711_raw", (-8388608.0, 8388607.0)),
    )
    channel_slopes: dict[str, tuple[float, float, tuple[float, float]]] = {}
    velocities: dict[str, dict[str, float]] = {"anomaly_score": score_kin}

    for ch, bounds in channel_specs:
        vals = [r.get("readings", {}).get(ch) for r in records]
        valid = [(float(t_min[i]), float(v)) for i, v in enumerate(vals) if isinstance(v, (int, float)) and not isinstance(v, bool)]
        if len(valid) >= 4:
            ct = np.asarray([p[0] for p in valid], dtype=float)
            cv = np.asarray([p[1] for p in valid], dtype=float)
            velocities[ch] = compute_rolling_kinematics(ct, cv)
            channel_slopes[ch] = (float(cv[-1]), _linear_slope(ct[-min(12, len(ct)):], cv[-min(12, len(cv)):]), bounds)

    # Fukuzono inverse-velocity Time-of-Failure on roof sag (distance_cm) & strain (hx711_raw)
    fukuzono_candidates: list[tuple[float, str]] = []
    for ch, direction in (("distance_cm", "decreasing"), ("hx711_raw", "increasing")):
        vals = [r.get("readings", {}).get(ch) for r in records]
        valid = [(float(t_min[i]), float(v)) for i, v in enumerate(vals) if isinstance(v, (int, float)) and not isinstance(v, bool)]
        if len(valid) >= 6:
            ct = np.asarray([p[0] for p in valid], dtype=float)
            cv = np.asarray([p[1] for p in valid], dtype=float)
            ttc = estimate_fukuzono_time_to_critical(ct, cv, direction=direction)
            if ttc is not None:
                fukuzono_candidates.append((ttc, ch))

    ttc_min: float | None = None
    fukuzono_driver: str | None = None
    if fukuzono_candidates:
        fukuzono_candidates.sort(key=lambda item: item[0])
        ttc_min, fukuzono_driver = fukuzono_candidates[0]

    last_ts = ts_list[-1]
    points: list[dict[str, Any]] = []
    for step_min in FORECAST_HORIZON_STEPS:
        pred_score = float(np.clip(scores[-1] + score_slope * step_min + 0.25 * score_kin["accel_per_min2"] * (step_min ** 1.2), 0.0, 100.0))
        horizon_band = conformal_radius * math.sqrt(step_min / 3.0)
        pt: dict[str, Any] = {
            "step_min": step_min,
            "timestamp": (last_ts + timedelta(minutes=step_min)).isoformat(),
            "predicted": round(pred_score, 2),
            "lower": round(max(0.0, pred_score - horizon_band), 2),
            "upper": round(min(100.0, pred_score + horizon_band), 2),
        }
        for ch, (last_v, slope_v, (lo, hi)) in channel_slopes.items():
            pt[ch] = round(float(np.clip(last_v + slope_v * step_min, lo, hi)), 2)
        points.append(pt)

    return {
        "available": True,
        "generated_at": last_ts.isoformat(),
        "horizon_minutes": 15,
        "experimental": True,
        "methodology_status": "Experimental inverse-velocity (Fukuzono 1/v) estimate — not validated on real mine collapse incidents.",
        "conformal_alpha": 0.05,
        "conformal_radius": round(conformal_radius, 2),
        "points": points,
        "velocities": velocities,
        "estimated_time_to_critical_min": ttc_min,
        "fukuzono_driver": fukuzono_driver,
    }


def analyze_piezo_fft(
    piezo_window: list[float],
    sample_rate_hz: float = 10.0,
) -> dict[str, Any]:
    """Analyze rolling piezo vibration window with FFT to detect high-frequency micro-fracture energy."""
    if len(piezo_window) < 8:
        return {
            "available": False,
            "dominant_freq_hz": 0.0,
            "high_freq_energy_ratio": 0.0,
            "microfracture_flag": False,
            "summary": "Collecting piezo window for FFT spectral check.",
        }

    arr = np.asarray(piezo_window[-32:], dtype=float)
    ac = arr - float(np.mean(arr))
    if float(np.std(ac)) < 5.0:
        return {
            "available": True,
            "dominant_freq_hz": 0.0,
            "high_freq_energy_ratio": 0.0,
            "microfracture_flag": False,
            "summary": "Low piezo oscillation energy (nominal).",
        }

    freqs = np.fft.rfftfreq(len(ac), d=1.0 / sample_rate_hz)
    power = np.abs(np.fft.rfft(ac)) ** 2
    # Ignore DC bin 0
    if len(power) <= 1:
        return {
            "available": False,
            "dominant_freq_hz": 0.0,
            "high_freq_energy_ratio": 0.0,
            "microfracture_flag": False,
            "summary": "Insufficient spectral bins.",
        }
    ac_freqs = freqs[1:]
    ac_power = power[1:]
    total_energy = float(np.sum(ac_power)) + 1e-9
    dom_idx = int(np.argmax(ac_power))
    dom_freq = float(ac_freqs[dom_idx])

    high_mask = ac_freqs >= (0.25 * sample_rate_hz)
    high_ratio = float(np.sum(ac_power[high_mask]) / total_energy)
    peak_amp = float(np.max(np.abs(ac)))
    microfracture = high_ratio >= 0.45 and peak_amp >= 150.0

    return {
        "available": True,
        "dominant_freq_hz": round(dom_freq, 2),
        "high_freq_energy_ratio": round(high_ratio, 3),
        "microfracture_flag": microfracture,
        "summary": (
            f"High-frequency micro-fracture vibration pattern ({dom_freq:.1f} Hz, {high_ratio * 100:.0f}% HF energy)"
            if microfracture
            else f"Piezo spectrum nominal (dominant {dom_freq:.1f} Hz, {high_ratio * 100:.0f}% HF energy)"
        ),
    }
