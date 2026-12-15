# CORE CUTTERS — Team Engineering Workflow & Integration Contracts

## 1. Team Roster & Branch Ownership

| Team Member | Role | Feature Branch (`from develop`) | Primary Module Ownership |
|---|---|---|---|
| **Nakka Gurusekhar** | Project Lead & Architecture | `feat/lead-architecture-integration` | API contracts (`schemas.py`), DB/deployment (`render.yaml`, `Dockerfile`), security/RBAC, CI/CD, PR integration into `develop` / `main` |
| **Devara Lakshmi Narasimha** | Embedded Firmware & Gateway | `feat/hardware-firmware-gateway` | `ESP32_NODE1_FIRMWARE/`, `ESP32_NODE2_FIRMWARE/`, `ESP32_HELMET_FIRMWARE/`, `firmware/`, `RASPBERRY_PI_GATEWAY/`, `gateway/` |
| **T. Keerthi Nethra** | ML, Precursor & Validation | `feat/ml-early-warning` | `backend/app/ml_engine.py`, `rf_forest.py`, `forecaster.py`, `dataset_audit.py`, `backend/scripts/`, `backend/app/artifacts/` |
| **Devaharshini S** | Frontend Dashboard & HRI UI | `feat/frontend-ops-ui` | `frontend/src/`, responsive layout, MineMap/Wearable cards, explainability & SOP copilot UX |

> **Branch Policy:** Never push work-in-progress directly to `main`. Feature branches merge into `develop` via tested PRs; `develop` merges into `main` only after full CI + E2E verification.

---

## 2. Canonical Module Boundaries

| Domain | Canonical Module | Mirror / Supporting Utility |
|---|---|---|
| Tunnel Node 1 & 2 Firmware | `ESP32_NODE1_FIRMWARE/`, `ESP32_NODE2_FIRMWARE/`, `firmware/shared/CoreCuttersCommon/` | `firmware/node1_esp32/`, `firmware/node2_esp32/` (Arduino IDE standalone sketches) |
| Smart Helmet + Vest Wearable | `ESP32_HELMET_FIRMWARE/` | `firmware/helmet_esp32s3/` (Arduino IDE standalone sketch) |
| Raspberry Pi 5 Edge Gateway | `RASPBERRY_PI_GATEWAY/gateway_service.py` (MQTT + SQLite outbox + downlink relay) | `gateway/rpi5_serial_bridge.py` (USB/UART serial bridge + `SYNC_BEACON`) |
| Backend Runtime & Dependencies | `backend/app/` (`backend/requirements.txt`) | `backend/requirements-ml.txt` (optional offline Pandas/OpenPyXL/Gradio tools) |

---

## 3. Documented Integration Contracts

1. **Edge → Gateway (`MQTT` / Serial):**
   - Topic hierarchy: `core-cutters/{organisation_id}/{site_id}/{gateway_id}/{node_id}/{telemetry|heartbeat|status|config|ack|beacon}`.
   - Beacon sync: Gateway broadcasts `SYNC_BEACON` every `10s`; Node 1 (`0–450 ms`), Node 2 (`500–950 ms`), and Helmets align slots or use randomized CSMA fallback.
   - Missing or disconnected hardware sensors MUST serialize `null` (never `0`). Raw MQ/piezo readings MUST remain explicitly tagged `ADC` / `ADC_COUNTS` until physical chamber calibration is verified.
2. **Gateway → Backend (`HTTP`):**
   - Authenticate via `X-Device-Key` (`CORE_CUTTERS_DEVICE_KEY`); never send human JWTs on `/api/v1/telemetry/ingest` or `/api/v1/devices/gateway/batch`.
   - Wearable packets set `node_type: "wearable"` and include `worker_id`, `worker_name`, `helmet_battery_pct`, `h2s_ppm`, `co_ppm`, `ch4_ppm`, `fall_detected`, `sos_pressed`, `local_alarm_active`, `vest_link_mode` (`wired_i2c` | `ble_wireless`), `heart_rate_bpm`, `spo2_pct`, and `body_temp_c`.
   - Downlink HRI commands supported: `EVACUATE_BUZZER`, `LED_STROBE_WARN`, `ACK_SOS_RESCUE_DISPATCHED`, `SAFE_ALL_CLEAR`.
3. **Backend ↔ Frontend (`REST` + `WebSocket`):**
   - All payloads strictly adhere to `backend/app/schemas.py` ↔ `frontend/src/types.ts`.
   - WebSockets authenticate via single-use 30s ticket (`POST /api/auth/ws-ticket` → `/ws/telemetry?ticket=...`).
   - Production default remains `SIM_ENABLED_ON_START=false` across `config.py`, `render.yaml`, and `docker-compose.yml`.

---

## 4. Required Merge Gate (Every PR into `develop` or `main`)

1. Backend + Gateway tests (from `backend/`):
   ```powershell
   .\.venv\Scripts\python.exe -m pytest .\tests ..\RASPBERRY_PI_GATEWAY\test_gateway_service.py -v
   ```
2. Frontend strict TypeScript & Vite production build (from `frontend/`):
   ```powershell
   npm run build
   ```
3. Hygiene check: `.env` and `*.db` remain untracked, `SIM_ENABLED_ON_START=false` preserved, zero secrets in diffs.
