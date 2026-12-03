"""Tests for ML anomaly detection, zero-MAD fallback, and explainability."""

from datetime import datetime, timezone

from app.ml_engine import DISCLAIMER, MIN_BASELINE_SAMPLES, analyze_telemetry
from app.sensor_health import DEFAULT_SENSOR_STATUS, evaluate_sensor_health
from app.simulator import TelemetrySimulator


def _build_normal_history(count: int = 12):
    sim = TelemetrySimulator(seed=7)
    now = datetime.now(timezone.utc)
    hist_n1 = []
    for _ in range(count):
        pkt = sim.generate_pair(dht11_node2_active=False)[0]
        h = evaluate_sensor_health(
            "node_1", pkt["readings"], DEFAULT_SENSOR_STATUS["node_1"], now, now=now
        )
        hist_n1.append({"readings": pkt["readings"], "health": h})
    return hist_n1


def test_insufficient_data_when_below_baseline_window():
    now = datetime.now(timezone.utc)
    hist = _build_normal_history(MIN_BASELINE_SAMPLES - 2)
    curr = hist[0]
    score, risk, exp = analyze_telemetry("node_1", curr["readings"], curr["health"], hist)
    assert score is None
    assert risk == "INSUFFICIENT_DATA"
    assert exp["disclaimer"] == DISCLAIMER


def test_normal_sample_scores_safe_and_anomaly_scores_critical():
    now = datetime.now(timezone.utc)
    hist = _build_normal_history(16)

    normal_pkt = TelemetrySimulator(seed=9).generate_pair()[0]["readings"]
    normal_h = evaluate_sensor_health(
        "node_1", normal_pkt, DEFAULT_SENSOR_STATUS["node_1"], now, now=now
    )
    score_n, risk_n, exp_n = analyze_telemetry("node_1", normal_pkt, normal_h, hist)
    assert score_n is not None
    assert risk_n == "SAFE"
    assert exp_n["disclaimer"] == DISCLAIMER

    # Inject severe combined gas + structural spike
    anomalous = dict(normal_pkt)
    anomalous["mq4_adc"] = 2900
    anomalous["piezo_adc"] = 2950
    anomalous["tilt_detected"] = True
    anom_h = evaluate_sensor_health(
        "node_1", anomalous, DEFAULT_SENSOR_STATUS["node_1"], now, now=now
    )
    score_a, risk_a, exp_a = analyze_telemetry("node_1", anomalous, anom_h, hist)
    assert score_a is not None and score_a > score_n
    assert risk_a == "CRITICAL"
    assert len(exp_a["top_contributors"]) > 0


def test_constant_baseline_zero_mad_handled_cleanly():
    now = datetime.now(timezone.utc)
    const_reading = {"mq2_adc": 500, "temp_c": None, "humidity_pct": None}
    const_h = evaluate_sensor_health(
        "node_2", const_reading, DEFAULT_SENSOR_STATUS["node_2"], now, now=now
    )
    hist = [{"readings": dict(const_reading), "health": const_h} for _ in range(12)]

    # Unchanged constant point should remain SAFE
    score_same, risk_same, _ = analyze_telemetry("node_2", const_reading, const_h, hist)
    assert score_same is not None
    assert risk_same == "SAFE"

    # Sudden departure from constant history should flag cleanly without ZeroDivisionError
    spike = {"mq2_adc": 2100, "temp_c": None, "humidity_pct": None}
    spike_h = evaluate_sensor_health(
        "node_2", spike, DEFAULT_SENSOR_STATUS["node_2"], now, now=now
    )
    score_diff, risk_diff, exp_diff = analyze_telemetry("node_2", spike, spike_h, hist)
    assert score_diff is not None
    assert risk_diff in ("WARNING", "CRITICAL")
    assert "shifted from constant baseline" in exp_diff["top_contributors"][0]["summary"]
