"""Phase 8 tests: BM25 RAG safety copilot, Gemini chat fallback/mock, and PDF shift reports."""

from unittest.mock import AsyncMock, MagicMock, patch

from app.config import get_settings
from app.rag_engine import retrieve_sops
from tests.conftest import login_as


def test_rag_retrieves_relevant_mining_sops():
    gas_sops = retrieve_sops("methane CH4 MQ4 gas accumulation withdrawal", top_k=3)
    assert len(gas_sops) == 3
    assert any("methane" in s["title"].lower() or "gas" in s["category"].lower() for s in gas_sops)
    assert all("source" in s and "content" in s and s["score"] > 0 for s in gas_sops)

    roof_sops = retrieve_sops("roof sag convergence displacement evacuation CMR", top_k=3)
    assert len(roof_sops) == 3
    assert any("roof" in s["title"].lower() or "strata" in s["category"].lower() for s in roof_sops)


def test_ai_diagnose_includes_citations_and_copilot_chat_fallback(client):
    viewer_hdrs = login_as(client, "viewer", "Viewer@1234")
    r = client.post(
        "/api/v1/telemetry/ingest",
        headers={"X-Device-Key": "core-cutters-dev-device-key"},
        json={
            "node_id": "node_1",
            "is_simulated": False,
            "readings": {
                "mq4_adc": 2150,
                "mq135_adc": 980,
                "mq2_adc": 1450,
                "temp_c": 29.0,
                "humidity_pct": 66.0,
                "tilt_detected": False,
                "accel_x": 0.04,
                "accel_y": -0.02,
                "accel_z": 1.0,
                "gyro_x": 0.2,
                "gyro_y": -0.1,
                "gyro_z": 0.0,
                "piezo_adc": 520,
                "hx711_raw": 148000,
                "distance_cm": 165.0,
            },
        },
    )
    assert r.status_code == 201

    diag_res = client.post(
        "/api/v1/ai/diagnose",
        headers=viewer_hdrs,
        json={"node_id": "node_1", "force_refresh": True},
    )
    assert diag_res.status_code == 200
    diag = diag_res.json()
    assert "citations" in diag
    assert len(diag["citations"]) >= 1

    chat_res = client.post(
        "/api/v1/ai/chat",
        headers=viewer_hdrs,
        json={
            "node_id": "node_1",
            "question": "MQ4 is rising above threshold, what CMR protocol should we follow?",
        },
    )
    assert chat_res.status_code == 200
    chat = chat_res.json()
    assert chat["mode"] == "local_deterministic"
    assert len(chat["answer"]) > 20
    assert len(chat["citations"]) >= 1
    assert "NODE_1" in chat["context_summary"]


def test_copilot_chat_with_mocked_gemini(client, monkeypatch):
    viewer_hdrs = login_as(client, "viewer", "Viewer@1234")
    monkeypatch.setenv("GEMINI_API_KEY", "test-fake-key-123")
    get_settings.cache_clear()

    fake_resp = MagicMock()
    fake_resp.status_code = 200
    fake_resp.json.return_value = {
        "candidates": [
            {
                "content": {
                    "parts": [
                        {
                            "text": (
                                "Per CMR 2017 Reg. 153, immediately withdraw personnel when CH4 rises "
                                "and restore auxiliary ventilation."
                            )
                        }
                    ]
                }
            }
        ]
    }
    fake_client = AsyncMock()
    fake_client.post.return_value = fake_resp
    fake_client.__aenter__.return_value = fake_client
    fake_client.__aexit__.return_value = False

    try:
        with patch("app.ai_advisor.httpx.AsyncClient", return_value=fake_client):
            res = client.post(
                "/api/v1/ai/chat",
                headers=viewer_hdrs,
                json={
                    "node_id": "node_1",
                    "question": "What evacuation threshold applies to methane accumulation?",
                },
            )
    finally:
        monkeypatch.setenv("GEMINI_API_KEY", "")
        get_settings.cache_clear()

    assert res.status_code == 200
    body = res.json()
    assert body["mode"] == "live_llm"
    assert "CMR 2017" in body["answer"]
    assert len(body["citations"]) >= 1


def test_shift_report_pdf_download(client):
    viewer_hdrs = login_as(client, "viewer", "Viewer@1234")
    res = client.get("/api/v1/audit/shift-report/pdf?hours=24", headers=viewer_hdrs)
    assert res.status_code == 200
    assert res.headers["content-type"].startswith("application/pdf")
    assert "attachment" in res.headers.get("content-disposition", "")
    assert res.content.startswith(b"%PDF-")
    assert len(res.content) > 800
