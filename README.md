# CORE CUTTERS — Mine Subsidence & Anomaly Monitoring Platform

> **Safety & Production Mode Notice**
> - CORE CUTTERS runs in strict **real-hardware mode by default (`SIM_ENABLED_ON_START=false`)** — no fake packets or mock inbox entries are emitted unless simulation/stress-test is explicitly enabled.
> - The ML engine performs **statistical + hybrid anomaly detection and experimental early-warning indicators** (`SAFE`, `WARNING`, `CRITICAL`, `INSUFFICIENT_DATA`). It does **not** predict exact mine-collapse timing and is not a certified life-safety instrument.
> - Live hardware telemetry (`is_simulated=false`) and simulated telemetry (`is_simulated=true`) are stored and scored **strictly separately**.

---

## Features
- **Hardware-Aligned Multi-Node Schema:**
  - **Node 1 (Structural & Gas):** MQ-4, MQ-135, MQ-2, DHT11, SW-520D Tilt, MPU6050 (6-axis IMU), Piezoelectric Vibration, HX711 Strain/Load, Ultrasonic Displacement, LED, Buzzer.
  - **Node 2 (Environmental & Gas):** MQ-2, DHT11 (natively modeled as `SENSOR_OFFLINE` until replacement hardware is installed), LED, Buzzer.
- **Sensor Health & Validation Engine:** Detects `GOOD`, `DEGRADED` (rail saturation / stuck constant readings / DHT11 out-of-accuracy band), `STALE`, `FAULT`, and `SENSOR_OFFLINE`.
- **ML Anomaly & Explainability Engine:** NumPy-based **Isolation Forest** + **Robust Modified Z-Score** + cross-node correlation, reporting ranked contributing channels and domain scores (`gas`, `structural`, `environment`).
- **Local Diagnostic Summary:** Explains current anomaly scores and sensor health without sending telemetry to an external AI service.
- **Role-Based Access Control (RBAC):** `Admin`, `Operator`, and `Viewer` accounts backed by `bcrypt` password hashing and JWT bearer auth.
- **Real-Time WebSocket Streaming:** Live dashboard updates, alert acknowledgement/resolution workflow, and CSV export.
- **Configurable Risk Thresholds & User Administration:** Authorized operators/admins can tune thresholds; admins can update roles and disable accounts.
- **Dark / Light Responsive UI:** Built with React, TypeScript, Tailwind CSS, and Recharts.
- **Cloud Packaging:** Docker-based deployment with persistent SQLite storage support.

## Model Scope
The academic report's UCI Gas Sensor Array experiment classifies methane versus carbon monoxide. That classifier is not a subsidence model and is not used by this dashboard. The current application uses a separate, online statistical anomaly detector over incoming sensor readings. It combines a NumPy isolation-tree ensemble, PCA reconstruction residual, temporal rate-of-change, and robust z-score channels. A local deterministic summary describes the resulting score and health indicators; it is not a generative-AI chat system. This model has not been trained or validated against mine-specific subsidence labels, calibrated mine instrumentation, or underground field data. Its `SAFE`, `WARNING`, and `CRITICAL` states are demonstration/monitoring indicators only, not a certified safety system or a prediction of collapse.

---

- **Tech Stack:**
  - **Backend:** Python 3.11+, FastAPI, Uvicorn / Gunicorn (`UvicornWorker`), SQLAlchemy 2.0 (PostgreSQL via `psycopg` or SQLite fallback), PyJWT, bcrypt, NumPy
  - **Frontend:** React 18, TypeScript, Vite, Tailwind CSS, Recharts, Lucide Icons, PWA Service Worker (`public/sw.js`)

## Upgraded Production Architecture
- **WebSocket Ticket Auth & Resilient Streaming:** Clients exchange a Bearer JWT for a short-lived (30s), single-use ticket via `POST /api/auth/ws-ticket` before connecting to `/ws/telemetry?ticket=...`. The frontend hook (`useTelemetrySocket.ts`) handles exponential backoff, 20s heartbeat pings, 5s HTTP polling fallback, and renders `LIVE (WS)`, `RECONNECTING`, or `POLLING FALLBACK` in the navbar.
- **Scoped Device API Keys (`X-Device-Key`):** Admins generate/revoke organization- and site-scoped API keys (`/api/v1/devices/api-keys`). Hardware telemetry ingestion (`/api/v1/telemetry/ingest`) requires `X-Device-Key` and rejects human JWTs.
- **Database Portability (`SQLite` ↔ `PostgreSQL`):** Reads `DATABASE_URL` (`postgres://` / `postgresql://` auto-normalized to `postgresql+psycopg://` with connection pooling), falling back to local SQLite when unset.
- **Alert Hysteresis, Cooldown & Downsampling:** Anomaly alerts require consecutive elevated frames (`ALERT_HYSTERESIS_FRAMES=2`) and enforce a per-node/metric cooldown (`ALERT_COOLDOWN_SECONDS=60`) across both alert creation and webhook dispatch. Historical queries support `1m`, `5m`, and `1h` time-bucketed averages.
- **Node Calibration & ML Transparency:** Operators/Admins can zero/tare load-cell, roof distance, and clean-air gas baselines (`POST /api/v1/devices/nodes/{node_id}/calibrate`); offsets are applied during preprocessing while `sensor_health.py` still validates raw hardware bounds. `ml_engine.py` surfaces `model_name`, `model_version`, and `confidence`.
- **Critical Alarm & PWA:** Critical node/alert states trigger an optional Web Audio API chime and banner with **Mute / Acknowledge** controls.

---

## Quick Start (Local Windows / Linux / Raspberry Pi 5)

### Windows One-Command Dev Launcher
```powershell
.\start-dev.ps1
```
*(Uses `backend\.venv\Scripts\python.exe -m uvicorn app.main:app --reload --host 0.0.0.0 --port 8000` so Windows Application Control `.exe` shim blocks are avoided.)*

---

## Folder Structure
```text
core-cutters-app/
├── backend/
│   ├── app/
│   │   ├── main.py            # FastAPI entrypoint, WebSocket & SPA static serving
│   │   ├── config.py          # Environment-driven configuration
│   │   ├── database.py        # SQLite/SQLAlchemy engine & session
│   │   ├── models.py          # ORM tables (User, NodeConfig, TelemetryRecord, AlertRecord)
│   │   ├── schemas.py         # Pydantic v2 contracts
│   │   ├── security.py        # bcrypt, JWT, RBAC, device API key, rate limiting
│   │   ├── sensor_health.py   # Validation & SENSOR_OFFLINE classification
│   │   ├── ml_engine.py       # IsolationForest + Robust Z-Score + Explainability
│   │   ├── simulator.py       # Explicit SIMULATED scenario generator
│   │   ├── pipeline.py        # Ingestion, alerting, seeding, WebSocket hub
│   │   └── routers/           # auth, telemetry, alerts, config_router
│   ├── tests/                 # Automated pytest suite
│   ├── requirements.txt
│   └── .env.example
├── frontend/
│   └── src/                   # React TypeScript dashboard
├── firmware/                  # ESP32 examples (unimplemented sensors send null)
├── gateway/                   # Raspberry Pi serial-to-HTTP bridge
├── Dockerfile
├── docker-compose.yml
├── render.yaml                # Optional provider-specific deployment template
├── docs/
│   └── SRS_AND_ARCHITECTURE.md
└── README.md
```

---

## Quick Start (Local Windows / Linux / Raspberry Pi 5)

### 1. Backend Setup
```powershell
cd core-cutters-app\backend
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
copy .env.example .env
```
*(On Raspberry Pi 5 / Linux, use `source .venv/bin/activate` and `cp .env.example .env`.)*

For production, set `ENVIRONMENT=production`, `SIM_ENABLED_ON_START=false`, a unique `JWT_SECRET_KEY` and `DEVICE_API_KEY` (each at least 32 characters), and a production `CORS_ORIGINS` allowlist. If the database has no active administrator, set both bootstrap admin variables for the first startup, then remove them. Startup refuses weak/default production secrets or an enabled simulator. Do not expose Uvicorn directly to the internet; terminate TLS at a trusted reverse proxy. Review and rotate any credentials already present in an existing database.

### 2. Build Frontend (Served directly by FastAPI)
```powershell
cd ..\frontend
npm ci
npm run build
```

### 3. Run the Application
Return to the backend directory:
```powershell
cd ..\backend
.venv\Scripts\uvicorn app.main:app --host 0.0.0.0 --port 8000
```
Open **http://localhost:8000** in your browser.

For frontend hot-reload development, run FastAPI on `:8000` and `npm run dev` inside `frontend/` on **http://localhost:5173**. The production build is served directly by FastAPI.

### Local Docker Demo
With Docker Desktop running, from the project root:
```powershell
docker compose up --build
```
Open **http://127.0.0.1:8000**. Compose binds to localhost and stores SQLite in a named volume. This runs the explicitly labeled simulator for evaluation; it is not a public cloud deployment.

---

## Standardized Cloud Deployment: Render Blueprint + Managed PostgreSQL (`render.yaml`)
CORE CUTTERS standardizes cloud hosting on **Render (`render.yaml`) + Managed PostgreSQL (`core-cutters-db`)** using the multi-stage Docker build (`gunicorn -k uvicorn.workers.UvicornWorker` on `$PORT`, health probe `GET /health`). Persistent container workers on Render sustain continuous `/ws/telemetry` WebSocket connections and durable storage, whereas serverless functions (such as `vercel.json`) cannot sustain persistent WebSockets and fall back to ephemeral `/tmp/core_cutters.db` SQLite (use Vercel strictly for optional static preview, never real mine telemetry persistence). **No cloud service has been deployed or purchased automatically.**

To deploy:
1. Push the project to a private GitHub repository (`.github/workflows/ci.yml` runs backend `pytest` + frontend `npm ci && npm run build`).
2. Connect the repository as a Blueprint in Render (`render.yaml`).
3. Set `ADMIN_INITIAL_PASSWORD` (at least 12 characters, non-default) in Render's environment prompts before first boot, and remove or rotate it once initialized.
4. Set `CORS_ORIGINS` to your deployed HTTPS URL.
5. Sign in as `admin`, create site-scoped Device API Keys under **Hardware & Config**, and create separate Viewer accounts for read-only users.

### Raspberry Pi 5 Gateway (`X-Device-Key` Setup)
Both [gateway/rpi5_serial_bridge.py](gateway/rpi5_serial_bridge.py) and [RASPBERRY_PI_GATEWAY/gateway_service.py](RASPBERRY_PI_GATEWAY/gateway_service.py) authenticate directly to `/api/v1/telemetry/ingest` using `X-Device-Key` and buffer packets in local SQLite when offline or on `401`/`403`/`5xx` responses:
```bash
export CORE_CUTTERS_API_URL="https://core-cutters-monitor.onrender.com"
export CORE_CUTTERS_DEVICE_KEY="cc_dev_your_scoped_key"
python gateway/rpi5_serial_bridge.py --port /dev/ttyUSB0
```

The app is a responsive website; it does not include an Android APK. The ML processing stays local to the app and does not send telemetry to an external AI provider. This is statistical anomaly detection, not a mine-trained subsidence model.

### Hardware Integration Readiness
The ESP32 examples send real ADC/digital channels implemented in their source. DHT11, MPU6050, and HX711 currently send `null` until their libraries and verified pin assignments are implemented; the backend reports these as sensor faults rather than inventing readings. Replace the device-key placeholder with a unique secret outside source control. The sketches have not been compiled against your exact board wiring or tested on the physical prototype.

## Seeded Evaluation Accounts
*(Login works with Email, Username, or the account's 8-character User ID)*
| Role | Email / Username | Password | UI Access |
|---|---|---|---|
| **Admin** | `admin@corecutters.local` / `admin` | `Admin@1234` | **6 Links:** Full SaaS Admin, 8-Char Credential Generator, Sites, Nodes, Webhooks, Alerts, Analytics |
| **Operator** | `operator@corecutters.local` / `operator` | `Operator@1234` | **5 Links:** Operations Overview, Simulator, Alerts Ack/Resolve, Hardware Toggles, Knowledge Hub |
| **Viewer** | `viewer@corecutters.local` / `viewer` | `Viewer@1234` | **3 Links:** Read-Only Overview, Analytics & CSV Export, Knowledge Hub |

*(You can also click **Register Org** on the login page to create a brand-new isolated organization with your own email, e.g. `king@mine.com`!)*

These accounts are created only outside production mode. Production startup disables accounts still using these known passwords and creates no demo accounts. Review existing databases and use a unique administrator credential before production use.

---

## Environment Variables (`.env`)
| Variable | Default | Description |
|---|---|---|
| `ENVIRONMENT` | `development` | Set `production` on Pi 5 / server deployment |
| `DATABASE_URL` | `sqlite:///./core_cutters.db` | SQLAlchemy DB connection string |
| `JWT_SECRET_KEY` | *(ephemeral in dev)* | **Required** long random secret in production |
| `DEVICE_API_KEY` | `core-cutters-dev-device-key` | Shared `X-Device-Key` header for ESP32 ingestion |
| `BOOTSTRAP_ADMIN_USERNAME` | *(empty)* | Required at first production startup only if no active admin exists |
| `BOOTSTRAP_ADMIN_PASSWORD` | *(empty)* | Initial production admin password; at least 12 characters and no more than 72 UTF-8 bytes |
| `CORS_ORIGINS` | `http://localhost:5173,...` | Allowed frontend origins |
| `SIM_ENABLED_ON_START` | `false` | Must remain `false` in production real-hardware deployments |
| `SIM_INTERVAL_SECONDS` | `2.5` | Simulation tick interval |

---

## Key API Endpoints
- `GET /health` — Lightweight root health check with DB connectivity probe (`200` / `503`)
- `GET /api/v1/health` — Public service metadata health check
- `POST /api/v1/auth/login` — Obtain JWT access token
- `POST /api/auth/ws-ticket` — Exchange Bearer JWT for a single-use 30s WebSocket ticket
- `GET /api/v1/auth/me` — Current authenticated user
- `GET / POST / PATCH /api/v1/auth/users` — Admin user management
- `GET / POST / DELETE /api/v1/devices/api-keys` — Manage scoped `X-Device-Key` credentials
- `POST / DELETE /api/v1/devices/nodes/{node_id}/calibrate` — Store/reset zero & tare baseline offsets
- `POST /api/v1/telemetry/ingest` — Hardware ingestion (`X-Device-Key` required; rejects user JWTs)
- `GET /api/v1/telemetry/latest` — Latest packets for `node_1` & `node_2`
- `GET /api/v1/telemetry/history` — Historical telemetry with optional `hours` & `bucket` (`auto|raw|1m|5m|1h`) downsampling
- `GET /api/v1/telemetry/export.csv` — Export telemetry
- `POST /api/v1/telemetry/simulator/control` — Start/stop/switch simulation scenario
- `GET / PATCH /api/v1/alerts` — List & acknowledge/resolve alerts (2-frame hysteresis + 60s cooldown)
- `POST /api/v1/ai/analyze` — Local deterministic diagnostic summary; no external AI provider
- `GET /api/v1/alerts/export.csv` — Export alert log as CSV
- `GET /api/v1/audit` and `GET /api/v1/audit/shift-report.md` — Audit history and shift report
- `GET / PATCH /api/v1/nodes` — View/update node sensor `ACTIVE`/`SENSOR_OFFLINE` state
- `WS /ws/telemetry?ticket=<ticket>` — Real-time authenticated telemetry & alert stream

---

## Running Tests & Regenerating Local ML Artifacts
```powershell
cd backend
.\.venv\Scripts\python.exe -m pytest .\tests -v
```
*(Gateway unit tests: `.\backend\.venv\Scripts\python.exe -m pytest .\RASPBERRY_PI_GATEWAY\test_gateway_service.py -v`)*

To regenerate local ML artifacts cleanly on a fresh clone (optional `core_cutters_clean/*.joblib` and `*.pt` checkpoints are gitignored and fall back deterministically if absent):
```powershell
cd backend
.\.venv\Scripts\python.exe .\scripts\train_rf_model.py
.\.venv\Scripts\python.exe .\scripts\train_real_datasets.py
# Optional Excel/panel leakage audit (requires backend/requirements-ml.txt):
.\.venv\Scripts\python.exe -m pip install -r requirements-ml.txt
.\.venv\Scripts\python.exe .\scripts\fix_structural_leakage.py
```

---

## Security & Operational Limitations
1. **Demo Credentials:** Seeded accounts (`admin`, `operator`, `viewer`) exist for local evaluation only; production startup disables accounts still using the documented passwords.
2. **HTTPS / TLS:** Put Nginx or Caddy with TLS in front of Uvicorn before exposing beyond localhost/LAN.
3. **Calibration:** Raw ESP32 ADC values (`0–4095`) and HX711 counts require physical calibration against reference gas/load standards before any field trial.
4. **No Collapse-Time Guarantee:** Anomaly scores reflect statistical departure from recent baseline behavior, not deterministic structural failure prediction.
5. **No Field Validation:** Live ESP32 ingestion is an API integration point; hardware transport, sensor calibration, LoRa bridging, and underground operation must be verified with the actual devices before any field use.
