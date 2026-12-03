# CORE CUTTERS — Engineering Guide & Project Brain

## Overview
**CORE CUTTERS** is a multi-tenant AI-enabled Underground Mine Subsidence & Safety Monitoring Platform built around a two-node ESP32 + Raspberry Pi 5 edge gateway architecture and a cloud/local web dashboard.

## Exact Stack
- **Frontend:** React 18, TypeScript (strict), Vite 5 (`rollup@npm:@rollup/wasm-node` — **do NOT remove this Windows Application Control workaround in `frontend/package.json`**), Tailwind CSS, Recharts, Lucide Icons.
- **Backend:** FastAPI, SQLAlchemy 2.0, Pydantic v2, PostgreSQL (`psycopg[binary]`) + SQLite local fallback, WebSockets (`POST /api/auth/ws-ticket` single-use ticket auth), FPDF2, BM25 RAG over CMR 2017 / DGMS SOPs.
- **Edge Gateway:** `RASPBERRY_PI_GATEWAY/gateway_service.py` and `rpi5_serial_bridge.py` authenticating via `X-Device-Key` (`CORE_CUTTERS_DEVICE_KEY` / `CORE_CUTTERS_API_URL`) with durable SQLite store-and-forward outbox and downlink relay polling (`EXHAUST_FAN_ON`, `EVAC_STROBE_ON`, `POWER_CUTOFF_RELAY`, `BUZZER_TEST`).
- **ML & AI Engine:** Per-node rolling median + EMA denoising, Hybrid RandomForest + Isolation Forest + PCA + Robust Z-Score ensemble (`ml_engine.py`, `rf_forest.py`), 15-min Holt + conformal bands + Fukuzono `1/v` forecaster (`forecaster.py`), and Gemini AI Diagnostic Advisor with 30s cache + deterministic local fallback.

## Verified Commands (Windows PowerShell Safe)
- **Start local dev stack:** `.\start-dev.ps1` (uses `.\.venv\Scripts\python.exe -m uvicorn` to avoid Application Control `.exe` shim blocks)
- **Run full test suite (from `backend/`):**
  `.\.venv\Scripts\python.exe -m pytest .\tests ..\RASPBERRY_PI_GATEWAY\test_gateway_service.py -v`
- **Build production frontend (from `frontend/`):**
  `npm run build`
- **Retrain RandomForest model (from `backend/`):**
  `.\.venv\Scripts\python.exe .\scripts\train_rf_model.py`

## Non-Negotiable Hardware, Data & AI Safety Rules
1. **Two-Node Architecture:** Preserve the ESP32 Node 1 (structural + gas, 9 sensor channels) + ESP32 Node 2 (environmental + gas) + Raspberry Pi 5 gateway ingestion architecture.
2. **Never Fabricate Sensor Readings:** Missing or `null` telemetry values MUST stay `NULL` / rejected / flagged; NEVER silently replace `null` or invalid readings with `0`.
3. **Node 2 DHT11 State:** Keep unavailable Node 2 DHT11 strictly marked `SENSOR_OFFLINE` (or `NOT_INSTALLED` where configured as unpopulated inventory) — never fabricate temperature or humidity values.
4. **Simulation Isolation:** Label all synthetic/demo/stress-test telemetry as `SIMULATED` (`is_simulated=true`) and keep it strictly isolated from live hardware records (`is_simulated=false`).
5. **Raw ADC Units:** Preserve raw MQ gas (`mq2_adc`, `mq4_adc`, `mq135_adc`) and piezo values with explicit unit `ADC`; never present uncalibrated ADC readings as calibrated `ppm` gas concentrations.
6. **AI & Safety Boundaries:** Never claim certified mine-collapse prediction. Anomaly indices, 15-minute forecasts, and Gemini/RAG advisories are early-warning decision support only and must NEVER mutate raw telemetry or safety thresholds.
