# CORE CUTTERS — Software Requirements Specification (SRS), Architecture & UI/UX Plan

> **Important Safety & Data Integrity Notice**
> - When running in **Demo / Simulation Mode**, all sensor readings, alerts, and status changes are clearly badged **`SIMULATED — NOT FOR REAL SAFETY DECISIONS`**.
> - The system performs **multi-sensor anomaly detection and early-warning risk classification** (`Safe`, `Warning`, `Critical`). It does **not** claim to predict the exact time of a mine collapse.
> - Missing or disconnected sensors (such as Node 2's unavailable DHT11) are explicitly tracked as **`SENSOR_OFFLINE`**, distinct from `0` or `NULL`.

---

## 1. Phase 2: Software Requirements Specification (SRS)

### 1.1 Application Name & Objective
- **Name:** **CORE CUTTERS** (Mine Condition & Anomaly Monitoring Platform)
- **Problem Solved:** Underground coal mine monitoring often relies on manual checks or isolated single-sensor thresholds. CORE CUTTERS unifies gas, environmental, structural, tilt, strain, vibration, and displacement telemetry from distributed ESP32 nodes into a central Raspberry Pi 5 / web platform with automated anomaly detection, explainability, and early-warning alerts.
- **Target Users:**
  1. **Admin:** Manages users, roles, node configurations, thresholds, and system settings.
  2. **Safety Operator:** Monitors live/simulated dashboards, acknowledges and resolves alerts, switches simulation scenarios, and exports logs.
  3. **Viewer (Guest / Reviewer):** Read-only access to live/simulated dashboards, sensor charts, and explainability summaries (ideal for faculty/demo evaluation).

### 1.2 Model & Safety Boundary
- The UCI Gas Sensor Array experiment described in the academic report classifies methane versus carbon monoxide. It is not a subsidence dataset and is not used as a mine-risk model by this application.
- The application uses a separate statistical anomaly detector over recent sensor baselines. Its risk labels are not calibrated for a specific mine and must not be used as the sole basis for evacuation or other safety decisions.
- Real hardware transport, sensor calibration, and underground field validation remain deployment work; successful API ingestion does not establish those capabilities.

### 1.3 Hardware Alignment (Source of Truth)
| Node | Role | Sensors & Actuators | Special Handling |
|---|---|---|---|
| **Node 1** | Structural & Gas Monitoring Node (ESP32) | MQ-4 (CH4), MQ-135 (Air Quality/NH3/CO2), MQ-2 (Flammable/Smoke), DHT11 (Temp/Humidity), SW-520D (Tilt switch), MPU6050 (3-axis Accel + Gyro), Piezoelectric Disc (Vibration), HX711 (Load/Strain), Ultrasonic (Displacement), LED, Buzzer | Supports raw ADC/unit inputs and `SIMULATED` / `LIVE` source tagging |
| **Node 2** | Environmental & Gas Node (ESP32) | MQ-2, DHT11, LED, Buzzer | DHT11 currently unavailable -> handled natively as `SENSOR_OFFLINE` until hardware is installed |
| **Central Gateway** | Edge Server (Raspberry Pi 5 / Local Host) | FastAPI Ingestion + ML Anomaly Engine + SQLite Storage + Web Dashboard | Works standalone on Windows laptop in Demo Mode or on Raspberry Pi 5 with live ESP32 HTTP ingestion; the provided Pi bridge forwards serial JSON over HTTP |

*(Note: While chapters of the draft academic report mention BME280 and LoRa, the physical prototype and this software implement the actual ESP32 + DHT11 + MQ + Ultrasonic + HX711 + MPU6050 + Piezo + SW-520D hardware inventory, with a modular ingestion API ready for Wi-Fi/HTTP or LoRa-bridged serial packets.)*

### 1.4 Functional Requirements
1. **Authentication & Role-Based Access Control (RBAC)**
   - Secure login/logout with hashed passwords and bearer JWT tokens.
   - Role permissions enforced on both API endpoints and UI controls (`Admin`, `Operator`, `Viewer`).
2. **Real-Time & Simulated Telemetry Stream**
   - Ingest real ESP32 JSON payloads via authenticated `POST /api/v1/telemetry/ingest`.
   - Built-in **Simulation Engine** (explicitly tagged `is_simulated: true`) with selectable scenarios (`Normal Baseline`, `Gas Spike`, `Structural Vibration & Tilt`, `Sensor Offline / Fault`, `Combined Critical Anomaly`).
   - Stream updates to the browser in real time via authenticated WebSocket.
3. **Validation & Sensor Health Engine**
   - Validate physical bounds, missing fields, stale timestamps, and stuck readings.
   - Assign per-sensor health states: `GOOD`, `DEGRADED`, `SENSOR_OFFLINE`, `STALE`, `FAULT`.
4. **Multi-Sensor Anomaly Detection & Explainability**
   - Per-node and cross-node anomaly scoring using NumPy-based isolation trees, PCA reconstruction residual, temporal rate-of-change, and robust z-score comparison.
   - Risk classification into `SAFE`, `WARNING`, `CRITICAL` (or `INSUFFICIENT_DATA` when baseline/sensors are offline).
   - **Explainability Panel:** Shows *which specific sensors* contributed to the anomaly score and *why* (e.g., `mq4_adc +4.2σ above baseline`, `mpu6050_accel_mag elevated`), without claiming exact collapse-time prediction.
   - **Local diagnostic summary:** Summarizes the local detector output and recommended checks. No external generative-AI provider receives telemetry.
5. **Alert Management & Audit History**
   - Automatic alert creation on transitions to `WARNING` or `CRITICAL` or `SENSOR_OFFLINE`.
   - Operators/Admins can acknowledge alerts with notes; full history stored in SQLite and exportable as CSV.
6. **Node & Calibration Configuration (Admin)**
   - Enable/disable individual sensors (e.g., toggle Node 2 DHT11 between `SENSOR_OFFLINE` and `ACTIVE` once replaced).
   - Adjust warning thresholds and sampling intervals.

### 1.5 Non-Functional Requirements
- **Security:** Password hashing (`bcrypt`/`argon2`), JWT expiry, device ingestion API key (`X-Device-Key`), strict Pydantic validation, parameterized SQLAlchemy queries (SQL injection protection), CORS allowlist, rate limiting on auth/ingest endpoints.
- **Performance:** Dashboard telemetry updates < 500 ms latency; anomaly scoring < 50 ms per packet; indexed SQLite queries for time-range charts.
- **Reliability:** Graceful handling of `NULL` / `SENSOR_OFFLINE` channels without crashing ML scoring.
- **Responsiveness & Accessibility:** Works cleanly on desktop (1280px+), tablet, and mobile viewports (375px+) with dark/light theme support and clear high-contrast status badges.

---

## 2. Phase 3: Technology Selection

| Layer | Selected Technology | Why Chosen |
|---|---|---|
| **Frontend** | **React 18 + TypeScript + Vite + Tailwind CSS + Lucide Icons** | Fast development, strict type safety for complex sensor schemas, clean responsive industrial UI, easy single-bundle build. |
| **Charts** | **Recharts** (or lightweight SVG/Canvas charts) | Clean responsive time-series charts in React with tooltips and multi-series overlays. |
| **Backend API** | **Python 3.11 + FastAPI + Uvicorn + Pydantic v2** | Already installed (`Python 3.11.9`); runs identically on Windows laptop and Raspberry Pi 5; native async WebSocket/SSE and strict schema validation. |
| **ML & Data** | **NumPy** | Lightweight, local anomaly detection using an isolation-tree ensemble, PCA residual, temporal rate-of-change, and robust z-score methods. No external AI API is called. |
| **Database** | **SQLite + SQLAlchemy 2.0** | Zero-setup file database ideal for Raspberry Pi 5 and local laptop; clean ORM models portable to PostgreSQL. |
| **Auth & Security** | **PyJWT + bcrypt** | Bearer-token authentication and salted password hashing; zero external auth service cost. |
| **Testing** | **pytest + httpx (Backend) & TypeScript/Vite production build (Frontend)** | Automated API, auth, validation, ML, and frontend type/build verification. |

---

## 3. Phase 4: UI/UX Design & Screen Architecture

### 3.1 Visual Direction
- **Theme:** High-contrast industrial safety console (**Dark Mode default** with **Light Mode toggle**).
- **Status Colors:**
  - `SAFE`: Emerald (`#10B981`)
  - `WARNING`: Amber (`#F59E0B`)
  - `CRITICAL`: Rose/Red (`#EF4444`)
  - `SENSOR_OFFLINE`: Slate/Muted (`#64748B`)
  - Persistent top banner whenever simulated data is active: **`SIMULATED DATA MODE — FOR DEMONSTRATION ONLY (NOT FOR REAL SAFETY DECISIONS)`**.

### 3.2 Screens & Interactive Flows (Zero Dead Buttons)
1. **Login Screen (`/login`)**
   - Username/password form with validation, loading state, error feedback, and optional quick-fill demo credentials notice for evaluation (seeded demo accounts documented in README).
2. **Monitoring Overview (`/`)**
   - Top System Health Banner (`SAFE` / `WARNING` / `CRITICAL` + Simulation vs Live badge).
   - Simulation Control Bar (for Operators/Admins: switch scenario, pause/resume stream, trigger single pulse).
   - **Node 1 Card (Structural & Gas):** MQ-4, MQ-135, MQ-2, DHT11, Ultrasonic, HX711, Piezo, SW-520D, MPU6050, LED/Buzzer state, per-sensor health pills.
   - **Node 2 Card (Environmental & Gas):** MQ-2, DHT11 (`SENSOR_OFFLINE` badge with explanation until sensor is added), LED/Buzzer state.
   - **ML Diagnostic Card:** Anomaly score gauge, cross-node correlation indicator, ranked top contributing sensors, and a local-only diagnostic summary.
3. **Time-Series & Analytics (`/analytics`)**
   - Interactive multi-sensor chart (Gas channels, Structural vibration/strain/displacement, Temperature/Humidity) with node filter and time-window selector (`5m`, `15m`, `1h`, `All`).
4. **Alerts & Incident Log (`/alerts`)**
   - Filterable table of `WARNING` / `CRITICAL` / `SENSOR_OFFLINE` events, Acknowledge action (Operator/Admin), and CSV Export button.
5. **Configuration & Hardware (`/settings`)** *(Admin / Operator view)*
   - Manage node sensor status and risk thresholds, provision nodes, configure optional outbound alert webhooks, and view hardware connection details. Admins can manage user accounts.

---

## 4. Development Roadmap (Phases 5–14)
1. **Phase 5–7 (Backend + Database + ML Core):** SQLite schema, auth/RBAC, validation + `SENSOR_OFFLINE` health engine, NumPy isolation-tree/PCA/temporal anomaly ensemble, ESP32 ingestion API, and scenario simulator.
2. **Phase 8 (Frontend UI):** React + Tailwind responsive dashboard implementing all 5 screens wired to live FastAPI endpoints & WebSocket stream.
3. **Phase 9–11 (Security & Testing):** Run the backend test suite and frontend production build. Physical hardware, cloud deployment, and browser validation remain separate verification steps and must not be claimed complete until performed.
4. **Phase 12–14 (Documentation & Delivery):** Provide setup, API overview, hardware limitations, security notes, and cloud preparation instructions. Cloud deployment and mine-field validation are not included in this delivery.
