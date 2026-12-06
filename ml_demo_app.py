"""Lightweight interactive ML demo for Hugging Face Spaces / Gradio using CORE CUTTERS' trained RF + precursor engine."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from pathlib import Path
import sys
from typing import Any

BACKEND_DIR = Path(__file__).resolve().parent / "backend"
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.ml_engine import analyze_telemetry  # noqa: E402
from app.sensor_health import evaluate_sensor_health  # noqa: E402


DEFAULT_BASELINE_COUNT = 16


def _build_synthetic_baseline(
    *,
    mq4_adc: float,
    mq135_adc: float,
    mq2_adc: float,
    piezo_adc: float,
    hx711_raw: float,
    distance_cm: float,
    accel_trend: float = 0.0,
) -> list[dict[str, Any]]:
    """Build a causal recent history buffer to demonstrate 5m/15m precursor dynamics."""
    now = datetime.now(timezone.utc)
    rows: list[dict[str, Any]] = []
    steps = DEFAULT_BASELINE_COUNT
    for i in range(steps):
        ts = now - timedelta(seconds=(steps - i) * 60)
        frac = max(0.0, (i - 4) / max(1, steps - 5))
        readings = {
            "mq4_adc": max(150.0, 520.0 + accel_trend * frac * max(0.0, mq4_adc - 520.0)),
            "mq135_adc": max(150.0, 480.0 + accel_trend * frac * max(0.0, mq135_adc - 480.0)),
            "mq2_adc": max(150.0, 440.0 + accel_trend * frac * max(0.0, mq2_adc - 440.0)),
            "piezo_adc": max(50.0, 180.0 + accel_trend * frac * max(0.0, piezo_adc - 180.0)),
            "hx711_raw": max(2000.0, 12000.0 + accel_trend * frac * max(0.0, hx711_raw - 12000.0)),
            "distance_cm": max(20.0, 210.0 - accel_trend * frac * max(0.0, 210.0 - distance_cm)),
            "accel_mag": 1.0 + accel_trend * frac * 0.15,
            "gyro_mag": 0.05 + accel_trend * frac * 0.10,
            "temp_c": 27.5,
            "humidity_pct": 62.0,
            "sw520d_tilt": 0,
        }
        sensor_cfg = {k: "ACTIVE" for k in ("mq4_adc", "mq135_adc", "mq2_adc", "piezo_adc", "hx711_raw", "distance_cm")}
        health = evaluate_sensor_health(
            node_id="demo_node",
            readings=readings,
            sensor_config=sensor_cfg,
            timestamp=ts,
        )
        rows.append({"timestamp": ts, "readings": readings, "health": health})
    return rows


def predict_subsidence_risk(
    *,
    mq4_adc: float = 540.0,
    mq135_adc: float = 495.0,
    mq2_adc: float = 455.0,
    piezo_adc: float = 195.0,
    hx711_raw: float = 12400.0,
    distance_cm: float = 208.0,
    accel_mag: float = 1.02,
    gyro_mag: float = 0.06,
    temp_c: float = 28.0,
    humidity_pct: float = 64.0,
    sw520d_tilt: int = 0,
    trend_intensity: float = 0.65,
) -> dict[str, Any]:
    """Run CORE CUTTERS' Hybrid RF + IsolationForest + 5m/15m precursor scorer without hardware."""
    now = datetime.now(timezone.utc)
    reading = {
        "mq4_adc": float(mq4_adc),
        "mq135_adc": float(mq135_adc),
        "mq2_adc": float(mq2_adc),
        "piezo_adc": float(piezo_adc),
        "hx711_raw": float(hx711_raw),
        "distance_cm": float(distance_cm),
        "accel_mag": float(accel_mag),
        "gyro_mag": float(gyro_mag),
        "temp_c": float(temp_c),
        "humidity_pct": float(humidity_pct),
        "sw520d_tilt": int(sw520d_tilt),
        "tilt_detected": bool(sw520d_tilt),
    }
    history = _build_synthetic_baseline(
        mq4_adc=mq4_adc,
        mq135_adc=mq135_adc,
        mq2_adc=mq2_adc,
        piezo_adc=piezo_adc,
        hx711_raw=hx711_raw,
        distance_cm=distance_cm,
        accel_trend=float(trend_intensity),
    )
    sensor_cfg = {k: "ACTIVE" for k in ("mq4_adc", "mq135_adc", "mq2_adc", "piezo_adc", "hx711_raw", "distance_cm")}
    health = evaluate_sensor_health(
        node_id="demo_node",
        readings=reading,
        sensor_config=sensor_cfg,
        timestamp=now,
    )
    score, risk_level, explainability = analyze_telemetry(
        node_id="demo_node",
        readings=reading,
        health=health,
        history_records=history,
        packet_timestamp=now,
    )
    return {
        "risk_level": risk_level,
        "anomaly_score": round(float(score), 2) if score is not None else 0.0,
        "rf_probabilities": explainability.get("rf_probabilities", {}),
        "precursor_dynamics": explainability.get("precursor_dynamics", {}),
        "top_drivers": explainability.get("feature_attributions", []),
    }


def _gradio_predict(
    mq4_adc: float,
    mq135_adc: float,
    mq2_adc: float,
    piezo_adc: float,
    hx711_raw: float,
    distance_cm: float,
    accel_mag: float,
    gyro_mag: float,
    temp_c: float,
    humidity_pct: float,
    sw520d_tilt: int,
    trend_intensity: float,
) -> tuple[str, float, dict[str, Any], dict[str, Any]]:
    res = predict_subsidence_risk(
        mq4_adc=mq4_adc,
        mq135_adc=mq135_adc,
        mq2_adc=mq2_adc,
        piezo_adc=piezo_adc,
        hx711_raw=hx711_raw,
        distance_cm=distance_cm,
        accel_mag=accel_mag,
        gyro_mag=gyro_mag,
        temp_c=temp_c,
        humidity_pct=humidity_pct,
        sw520d_tilt=sw520d_tilt,
        trend_intensity=trend_intensity,
    )
    return (
        res["risk_level"],
        res["anomaly_score"],
        res["rf_probabilities"],
        res["precursor_dynamics"],
    )


def build_gradio_demo():
    """Build optional Gradio UI (Hugging Face Spaces compatible)."""
    import gradio as gr  # type: ignore[import-not-found]

    return gr.Interface(
        fn=_gradio_predict,
        inputs=[
            gr.Slider(200, 4000, value=540, label="MQ-4 CH4 (ADC)"),
            gr.Slider(200, 4000, value=495, label="MQ-135 Air Quality (ADC)"),
            gr.Slider(200, 4000, value=455, label="MQ-2 Smoke/LPG (ADC)"),
            gr.Slider(50, 4000, value=195, label="Piezo Micro-Seismic (ADC)"),
            gr.Slider(1000, 90000, value=12400, label="HX711 Roof Support Load"),
            gr.Slider(40, 300, value=208, label="Ultrasonic Roof Distance (cm)"),
            gr.Slider(0.5, 4.0, value=1.02, step=0.05, label="IMU Acceleration Mag (g)"),
            gr.Slider(0.0, 5.0, value=0.06, step=0.05, label="IMU Gyro Mag (rad/s)"),
            gr.Slider(15, 65, value=28.0, step=0.5, label="Ambient Temp (°C)"),
            gr.Slider(10, 100, value=64.0, step=1.0, label="Humidity (%)"),
            gr.Radio([0, 1], value=0, label="SW-520D Tilt Switch"),
            gr.Slider(0.0, 1.0, value=0.65, step=0.05, label="5m/15m Ramp Trend Intensity"),
        ],
        outputs=[
            gr.Label(label="Predicted Tier (SAFE / WARNING / CRITICAL)"),
            gr.Number(label="Hybrid Anomaly Score (0-100)"),
            gr.JSON(label="Random Forest Class Probabilities"),
            gr.JSON(label="5m / 15m Precursor Dynamics"),
        ],
        title="CORE CUTTERS — Mine Subsidence & Early-Warning ML Demo",
        description=(
            "Interactive sandbox for the trained Hybrid RF + IsolationForest + "
            "5m/15m Precursor Kinematics model (Amrita Vishwa Vidyapeetham, Nagercoil Campus)."
        ),
        examples=[
            [540, 495, 455, 195, 12400, 208, 1.02, 0.06, 28.0, 64.0, 0, 0.0],
            [1680, 1420, 1310, 1180, 28500, 174, 1.18, 0.25, 31.5, 74.0, 0, 0.85],
            [2950, 2480, 2320, 2650, 54000, 138, 2.10, 1.45, 36.0, 82.0, 1, 1.0],
        ],
    )


if __name__ == "__main__":
    demo = build_gradio_demo()
    demo.launch()
