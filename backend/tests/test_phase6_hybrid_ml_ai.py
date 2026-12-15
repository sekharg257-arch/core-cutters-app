"""Phase 6 tests: signal denoising, Hybrid RF + IsolationForest scoring, and Gemini AI advisor."""

import asyncio
from datetime import datetime, timezone
import json
from pathlib import Path

import httpx

from app.ai_advisor import generate_ai_advisory, reset_ai_cache
from app.config import get_settings
from app.ml_engine import ARTIFACTS_DIR, _load_rf_bundle, analyze_telemetry, get_model_metrics
from app.sensor_health import DEFAULT_SENSOR_STATUS, evaluate_sensor_health
from app.simulator import TelemetrySimulator
from scripts.train_rf_model import train_and_save
from tests.conftest import login_as


def _normal_history(count: int = 14) -> list[dict]:
    sim = TelemetrySimulator(seed=11)
    now = datetime.now(timezone.utc)
    hist = []
    for _ in range(count):
        pkt = sim.generate_pair(dht11_node2_active=False)[0]
        h = evaluate_sensor_health(
            "node_1", pkt["readings"], DEFAULT_SENSOR_STATUS["node_1"], now, now=now
        )
        hist.append({"readings": pkt["readings"], "health": h})
    return hist


def test_signal_denoising_filters_single_frame_adc_spike_but_keeps_sustained_hazard():
    now = datetime.now(timezone.utc)
    hist = _normal_history(14)

    # Single-frame isolated ADC noise spike on mq4_adc (all other channels nominal)
    noisy = dict(hist[-1]["readings"])
    noisy["mq4_adc"] = 980  # single-frame ADC glitch
    noisy_h = evaluate_sensor_health(
        "node_1", noisy, DEFAULT_SENSOR_STATUS["node_1"], now, now=now
    )
    _, risk_noisy, exp_noisy = analyze_telemetry("node_1", noisy, noisy_h, hist)
    assert "mq4_adc" in exp_noisy["noise_filtered_channels"]
    assert risk_noisy == "SAFE"

    # Real sustained hazard (>= 2 consecutive frames on mq4_adc) triggers WARNING/CRITICAL
    sustained_hist = hist + [{"readings": dict(noisy, mq4_adc=1650), "health": noisy_h}]
    sustained_pkt = dict(noisy, mq4_adc=1720)
    sustained_h = evaluate_sensor_health(
        "node_1", sustained_pkt, DEFAULT_SENSOR_STATUS["node_1"], now, now=now
    )
    _, risk_sustained, exp_sustained = analyze_telemetry(
        "node_1", sustained_pkt, sustained_h, sustained_hist
    )
    assert risk_sustained in ("WARNING", "CRITICAL")
    assert exp_sustained["noise_filtered_channels"] == []


def test_hybrid_rf_and_isolation_forest_outputs_and_artifact():
    assert (ARTIFACTS_DIR / "rf_mine_model.joblib").is_file()
    assert (ARTIFACTS_DIR / "model_metrics.json").is_file()

    now = datetime.now(timezone.utc)
    hist = _normal_history(15)

    # Normal sample
    normal = dict(hist[-1]["readings"])
    normal_h = evaluate_sensor_health(
        "node_1", normal, DEFAULT_SENSOR_STATUS["node_1"], now, now=now
    )
    fused_n, risk_n, exp_n = analyze_telemetry("node_1", normal, normal_h, hist)
    assert risk_n == "SAFE"
    assert exp_n["model_name"] == "Hybrid RF + IsolationForest"
    assert exp_n["model_version"] == "3.0.0"
    assert 0.0 <= exp_n["rf_probability"] <= 1.0
    assert abs(sum(exp_n["rf_class_probabilities"].values()) - 1.0) < 0.02
    assert "rf_hazard_score" in exp_n
    assert exp_n["training_accuracy"] is not None

    # Critical multi-domain hazard
    crit = dict(normal)
    crit["mq4_adc"] = 2850
    crit["mq2_adc"] = 2500
    crit["piezo_adc"] = 2750
    crit["hx711_raw"] = 144000
    crit["distance_cm"] = 165.0
    crit["tilt_detected"] = True
    crit_h = evaluate_sensor_health(
        "node_1", crit, DEFAULT_SENSOR_STATUS["node_1"], now, now=now
    )
    fused_c, risk_c, exp_c = analyze_telemetry("node_1", crit, crit_h, hist)
    assert risk_c == "CRITICAL"
    assert fused_c > fused_n
    assert exp_c["rf_probability"] >= 0.70
    assert exp_c["rf_predicted_class"] == "CRITICAL"
    assert exp_c["confidence"] > 50.0


def test_train_rf_model_csv_retraining(tmp_path):
    csv_file = tmp_path / "telemetry_export.csv"
    rows = [
        "mq4_adc,mq135_adc,mq2_adc,temp_c,humidity_pct,piezo_adc,hx711_raw,distance_cm,risk_level"
    ]
    for i in range(15):
        rows.append(f"{610 + i},{535 + i},{570 + i},28.0,63.0,{135 + i},{124500 + i},185.0,SAFE")
    for i in range(15):
        rows.append(f"{1450 + i},{1200 + i},{1350 + i},31.0,65.0,{980 + i},{131000 + i},177.0,WARNING")
    for i in range(15):
        rows.append(f"{2750 + i},{2200 + i},{2550 + i},34.0,68.0,{2550 + i},{145000 + i},162.0,CRITICAL")
    csv_file.write_text("\n".join(rows), encoding="utf-8")

    # Snapshot tracked artifact files before CSV retrain test so pytest never leaves git dirty
    tracked = ("rf_mine_model.joblib", "rf_subsidence_model.pkl", "model_metrics.json")
    snapshots = {
        name: (ARTIFACTS_DIR / name).read_bytes()
        for name in tracked
        if (ARTIFACTS_DIR / name).is_file()
    }
    try:
        metrics_csv = train_and_save(csv_file)
        assert metrics_csv["data_source"] == "csv:telemetry_export.csv"
        assert metrics_csv["accuracy"] >= 0.85
    finally:
        for name, data in snapshots.items():
            (ARTIFACTS_DIR / name).write_bytes(data)
        _load_rf_bundle.cache_clear()
        get_model_metrics.cache_clear()


def test_gemini_ai_advisor_parsing_caching_and_fallback(client, monkeypatch):
    reset_ai_cache()
    operator_hdrs = login_as(client, "operator", "Operator@1234")
    assert client.post("/api/v1/telemetry/simulator/pulse", headers=operator_hdrs).status_code == 200

    # 1. Missing API key -> local_fallback cleanly
    monkeypatch.setenv("GEMINI_API_KEY", "")
    get_settings.cache_clear()
    resp_local = client.post(
        "/api/v1/ai/analyze",
        headers=operator_hdrs,
        json={"node_id": "node_1", "force_refresh": True},
    )
    assert resp_local.status_code == 200
    d_local = resp_local.json()
    assert d_local["provider"] == "local_fallback"
    assert d_local["mode"] == "local_deterministic"
    assert d_local["root_cause"]
    assert len(d_local["recommended_actions"]) >= 1

    # 2. Mocked Gemini API success + 30s cache + force_refresh
    reset_ai_cache()
    monkeypatch.setenv("GEMINI_API_KEY", "test-gemini-key")
    monkeypatch.setenv("GEMINI_MODEL", "gemini-3.5-flash-lite")
    get_settings.cache_clear()

    call_count = {"n": 0}

    class FakeResp:
        status_code = 200

        def raise_for_status(self):
            return None

        def json(self):
            return {
                "candidates": [
                    {
                        "content": {
                            "parts": [
                                {
                                    "text": json.dumps(
                                        {
                                            "root_cause": "Simulated methane and vibration increase on Node 1.",
                                            "sensor_fault_likelihood": "Low (readings within ADC range)",
                                            "recommended_actions": [
                                                "Verify auxiliary ventilation fan speed.",
                                                "Inspect MQ-4 baseline drift.",
                                            ],
                                            "severity_assessment": "WARNING - Early-stage anomaly",
                                        }
                                    )
                                }
                            ]
                        }
                    }
                ]
            }

    class FakeAsyncClient:
        def __init__(self, *args, **kwargs):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, exc_type, exc, tb):
            return False

        async def post(self, url, **kwargs):
            call_count["n"] += 1
            assert "gemini-3.5-flash-lite:generateContent" in url
            assert kwargs["headers"]["x-goog-api-key"] == "test-gemini-key"
            return FakeResp()

    monkeypatch.setattr("app.ai_advisor.httpx.AsyncClient", FakeAsyncClient)

    r1 = client.post("/api/v1/ai/diagnose", headers=operator_hdrs, json={"node_id": "node_1"})
    assert r1.status_code == 200
    j1 = r1.json()
    assert j1["provider"] == "gemini"
    assert j1["model_used"] == "gemini-3.5-flash-lite"
    assert j1["mode"] == "live_llm"
    assert j1["cached"] is False
    assert j1["root_cause"].startswith("Simulated methane")
    assert call_count["n"] == 1

    # Cached within 30s
    r2 = client.post("/api/v1/ai/analyze", headers=operator_hdrs, json={"node_id": "node_1"})
    assert r2.status_code == 200
    assert r2.json()["cached"] is True
    assert call_count["n"] == 1

    # force_refresh bypasses 30s cache
    r3 = client.post(
        "/api/v1/ai/analyze",
        headers=operator_hdrs,
        json={"node_id": "node_1", "force_refresh": True},
    )
    assert r3.status_code == 200
    assert r3.json()["cached"] is False
    assert call_count["n"] == 2

    # 3. HTTP 429 or Timeout -> graceful fallback to local_fallback
    reset_ai_cache()

    class RateLimitedClient(FakeAsyncClient):
        async def post(self, url, **kwargs):
            req = httpx.Request("POST", url)
            resp = httpx.Response(429, request=req)
            raise httpx.HTTPStatusError("429 Too Many Requests", request=req, response=resp)

    monkeypatch.setattr("app.ai_advisor.httpx.AsyncClient", RateLimitedClient)
    r_429 = client.post("/api/v1/ai/analyze", headers=operator_hdrs, json={"node_id": "node_1"})
    assert r_429.status_code == 200
    assert r_429.json()["provider"] == "local_fallback"

    reset_ai_cache()

    class TimeoutClient(FakeAsyncClient):
        async def post(self, url, **kwargs):
            raise httpx.ReadTimeout("Timed out")

    monkeypatch.setattr("app.ai_advisor.httpx.AsyncClient", TimeoutClient)
    r_timeout = client.post("/api/v1/ai/analyze", headers=operator_hdrs, json={"node_id": "node_1"})
    assert r_timeout.status_code == 200
    assert r_timeout.json()["provider"] == "local_fallback"

    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    monkeypatch.delenv("GEMINI_MODEL", raising=False)
    get_settings.cache_clear()
