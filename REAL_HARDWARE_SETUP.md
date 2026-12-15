# CORE CUTTERS — Real Hardware & Production Deployment Runbook

**Project:** CORE CUTTERS — AI-Enabled Low-Cost Real-Time Mine Subsidence Monitoring, Prediction & Wearable HRI System (*Amrita Vishwa Vidyapeetham, Nagercoil Campus*)  
CORE CUTTERS runs strictly in **real-hardware ingestion mode** (`SIM_ENABLED_ON_START=false`).  
No synthetic packets or mock inbox entries are injected on startup; nodes remain `OFFLINE — WAITING FOR HARDWARE TELEMETRY` until authentic ESP32 Tunnel Nodes (`Node 1..N`), Smart Helmet (`ESP32-S3-WROOM-1` + `SX1262`), Smart Vest (`ESP32-C3`/`nRF52840` BLE or 4-wire I2C), or Raspberry Pi 5 gateway packets arrive via `POST /api/v1/telemetry/ingest` authenticated with `X-Device-Key`.

Supported calibrated tunnel sensors & power monitoring include: `MQ-4` / `TGS2610-E00` (`ch4_ppm`), `MQ-7` / `ZE16B-CO` (`co_ppm`), `MQ-136` (`h2s_ppm`), electrochemical O₂ (`o2_pct`), `MQ-135`/`MQ-2` (`air_quality_raw`), `JSN-SR04T`/`VL53L0X` (`displacement_mm`), `HX711` load cell (`strain_hx711`), piezo vibration (`piezo_vibration`), `MPU6050`/`SW-520D` (`tilt_deg`), `BME280`/`BME680`/`DHT11`/`DHT22` (`temperature_c`, `humidity_pct`, `pressure_hpa`), local `led_status`/`buzzer_active`, LoRa `lora_rssi`/`lora_snr`, **`12V 5200mAh` + `12V→5V/3.3V` tunnel node power** (`battery_pct`), and **`3.7V 2500mAh` LiPo + `TP4056` + `TPS63020` Buck-Boost `3.3V` Smart Helmet power** (rated across full `3.0–4.2V` LiPo discharge; replaces `AMS1117-3.3V`) paired with `DS18B20`/`MLX90614` + `MAX30102` + `ESP32-C3`/`nRF52840` BLE / 4-wire I2C vest link.

---

## 1. Flash ESP32 Node 1 & Node 2 Firmware

### Node 1 — Surface / Tunnel Face Structural & Gas (`firmware/node1_esp32/node1_esp32.ino`)
- **Channels**: `mq4_adc` (`GPIO 34`), `mq135_adc` (`GPIO 35`), `mq2_adc` (`GPIO 32`), `piezo_adc` (`GPIO 33` + `1MΩ`/`3.3V` Zener), `sw520d_tilt` (`GPIO 25`), Ultrasonic HC-SR04/JSN-SR04T (`TRIG` `GPIO 27`, `ECHO` `GPIO 13` via `1 kΩ / 2 kΩ` `5V→3.3V` divider — avoids strapping `GPIO 12` and SPI `GPIO 18/19`), LoRa RA-02 / SX1262 (`NSS` `GPIO 5`, gateway-beacon-synced TDMA slot `[0..450ms]`), Status LED (`GPIO 2`), Buzzer (`GPIO 26`).
- **PlatformIO alternative**: `ESP32_NODE1_FIRMWARE/` (`pio run -t upload`).

### Node 2 — Underground Drift Gas (`firmware/node2_esp32/node2_esp32.ino`)
- **Channels**: `mq2_adc` (GPIO 34), LoRa RA-02 (`NSS` GPIO 5, TDMA slot `[500..950ms]`), Status LED (GPIO 2), Buzzer (GPIO 15). Missing DHT11 sends `null` for `temp_c` / `humidity_pct` so the backend accurately classifies it as `SENSOR_OFFLINE`.
- **PlatformIO alternative**: `ESP32_NODE2_FIRMWARE/` (`pio run -t upload`).

### Node 3 / Wearable HRI Node — Smart Helmet (`ESP32-S3`) + Smart Vest
- **Wearable Channels**: `worker_id`, `worker_name`, `helmet_battery_pct`, `vest_link_mode` (`wired_i2c` | `ble_wireless`), `heart_rate_bpm`, `spo2_pct`, `body_temp_c`, `fall_detected`, `sos_pressed` (`GPIO 0`), `local_alarm_active` (`90 dB` buzzer + red LED), plus helmet `ch4_ppm` / `co_ppm` / `h2s_ppm`.
- Provision in **Hardware & Nodes → Provision New Monitoring Node** with profile `wearable_hri` (e.g., `helmet_01`), and verify HRI downlink dispatch via `POST /api/v1/commands/dispatch` (`EVACUATE_BUZZER`, `LED_STROBE_WARN`, `ACK_SOS_RESCUE_DISPATCHED`, `SAFE_ALL_CLEAR`).
- See [EASYEDA_PCB_AND_FIELD_GUIDE.md](EASYEDA_PCB_AND_FIELD_GUIDE.md) for full 2-layer PCB netlist, voltage dividers, Zener clamp, and pre-power multimeter checklist.

### Configure Before Flashing (Arduino IDE 2.x or `arduino-cli`)
Edit the top of both `.ino` sketches:
```cpp
#define USE_SERIAL_BRIDGE 0   // Set to 1 if streaming JSON over USB/LoRa Serial to Raspberry Pi 5

const char* WIFI_SSID  = "YOUR_MINE_WIFI_SSID";
const char* WIFI_PASS  = "YOUR_MINE_WIFI_PASSWORD";
const char* INGEST_URL = "https://your-core-cutters-host/api/v1/telemetry/ingest"; // or http://<LAN_IP>:8000/api/v1/telemetry/ingest
const char* DEVICE_KEY = "cc_dev_<PASTE_REAL_KEY_FROM_WEB_APP>";
```

Compile & flash via `arduino-cli` (Linux / macOS / Windows):
```bash
arduino-cli core install esp32:esp32
arduino-cli compile --fqbn esp32:esp32:esp32 firmware/node1_esp32
arduino-cli upload  --fqbn esp32:esp32:esp32 -p /dev/ttyUSB0 firmware/node1_esp32

arduino-cli compile --fqbn esp32:esp32:esp32 firmware/node2_esp32
arduino-cli upload  --fqbn esp32:esp32:esp32 -p /dev/ttyUSB1 firmware/node2_esp32
```

---

## 2. Register Site, Generate Real `X-Device-Key`, & Start Raspberry Pi 5 Gateway

1. Sign in to the CORE CUTTERS dashboard as an **Administrator**.
2. Open **Hardware & Nodes** (`Settings` tab):
   - Create/verify your **Mine Site** (e.g., `Mine Alpha — Section A`).
   - Under **Device API Keys**, create a site-scoped key (calls `POST /api/v1/devices/api-keys`) and copy the one-time `cc_dev_...` secret.
   - Optionally register a named gateway (`POST /api/v1/devices/gateways`) and attach `node_1` & `node_2` (`POST /api/v1/devices/nodes`) for gateway heartbeat tracking.

### Option A — Serial / USB LoRa Receiver Bridge (`gateway/rpi5_serial_bridge.py`)
Use this when ESP32 / LoRa RA-02 receiver forwards newline-delimited JSON over `/dev/ttyUSB0` (or `COM3` on Windows):
```bash
cd core-cutters-app/gateway
python3 -m venv .venv && source .venv/bin/activate
pip install pyserial httpx

export CORE_CUTTERS_API_URL="https://your-core-cutters-host"
export CORE_CUTTERS_DEVICE_KEY="cc_dev_<YOUR_REAL_DEVICE_KEY>"

python rpi5_serial_bridge.py --port /dev/ttyUSB0 --baud 115200
```
On Windows PowerShell:
```powershell
$env:CORE_CUTTERS_API_URL="http://127.0.0.1:8000"
$env:CORE_CUTTERS_DEVICE_KEY="cc_dev_<YOUR_REAL_DEVICE_KEY>"
python .\gateway\rpi5_serial_bridge.py --port COM3 --baud 115200
```

### Option B — Full MQTT + SQLite-WAL Store-and-Forward Service (`RASPBERRY_PI_GATEWAY/gateway_service.py`)
Use this on Raspberry Pi 5 with Mosquitto TLS broker:
```bash
cd core-cutters-app/RASPBERRY_PI_GATEWAY
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt

export ORGANISATION_ID="1"
export SITE_ID="1"
export GATEWAY_ID="rpi5-gw-01"
export MQTT_HOST="localhost"
export MQTT_PORT="8883"
export MQTT_USERNAME="gateway"
export MQTT_PASSWORD="strong-mqtt-password"
export MQTT_CA_FILE="/etc/mosquitto/ca.crt"
export CORE_CUTTERS_API_URL="https://your-core-cutters-host"
export CORE_CUTTERS_DEVICE_KEY="cc_dev_<YOUR_REAL_DEVICE_KEY>"
export OUTBOX_DB="/var/lib/core-cutters-gateway/outbox.sqlite3"

python gateway_service.py
```
For automatic boot startup on Raspberry Pi OS, install `RASPBERRY_PI_GATEWAY/core-cutters-gateway.service` into `/etc/systemd/system/` and run `sudo systemctl enable --now core-cutters-gateway`.

---

## 3. Configure Real Gmail App Password & Telegram Alerts (`backend/.env`)

1. Enable **2-Step Verification** on the Google account used for mine alerts, then generate a **16-character Gmail App Password** at Google Account → Security → App passwords.
2. Create a Telegram Bot via `@BotFather` (`/newbot`) and obtain `TELEGRAM_BOT_TOKEN` + target `TELEGRAM_CHAT_ID`.
3. Update `backend/.env` (or `.env` alongside `docker-compose.yml`):
```env
SIM_ENABLED_ON_START=false

GMAIL_SENDER=your-alert-sender@gmail.com
GMAIL_APP_PASSWORD=xxxx xxxx xxxx xxxx
ADMIN_ALERT_GMAIL=mine.safety.lead@gmail.com

TELEGRAM_BOT_TOKEN=1234567890:AAF...
TELEGRAM_CHAT_ID=-1001234567890
```
4. Restart the backend and verify real alert dispatch in **Alerts → Gmail & Quick Dispatch** (or `POST /api/v1/gmail/test` and `POST /api/v1/notifications/test-gmail`).

---

## 4. Production Deployment (Render Single-URL Docker / Docker Compose)

### Option A — Standardized Cloud Deployment on Render + Managed PostgreSQL (`render.yaml`)
*(Recommended for real production deployments: Render runs persistent container workers required for continuous `/ws/telemetry` WebSocket streams and Managed PostgreSQL `core-cutters-db`. Vercel serverless functions cannot sustain persistent WebSockets and fall back to ephemeral `/tmp/core_cutters.db` SQLite, so `vercel.json` is suitable only for non-persistent previews.)*
1. Push your repository to GitHub (`sekharg257-arch/core-cutters-app`).
2. In the **Render Dashboard**, choose **New → Blueprint**, select `sekharg257-arch/core-cutters-app`, and let Render read `render.yaml`:
   - Provisions a Docker `web` service (`runtime: docker`, `healthCheckPath: /health`) plus managed PostgreSQL (`core-cutters-db`).
   - Enforces `SIM_ENABLED_ON_START=false`, `ENVIRONMENT=production`, auto-generated `JWT_SECRET` & `DEVICE_API_KEY`, and coordinates `MINE_LATITUDE=23.7957`, `MINE_LONGITUDE=86.4304`.
   - Prompted `sync: false` secrets to fill in Render: `ADMIN_INITIAL_PASSWORD`, `GMAIL_SENDER`, `GMAIL_APP_PASSWORD`, `ADMIN_ALERT_GMAIL`, `TELEGRAM_BOT_TOKEN`, `TELEGRAM_CHAT_ID`.
   - Serves the built React SPA (`frontend/dist`), `/api/v1/*`, `/health`, and `/ws/telemetry` under **one** `https://<service>.onrender.com` URL.
3. Point your **Raspberry Pi 5 LoRa Gateway** (`RASPBERRY_PI_GATEWAY/gateway_service.py`) to that single Render URL:
   ```bash
   export CORE_CUTTERS_API_URL="https://<service>.onrender.com"
   export CORE_CUTTERS_DEVICE_KEY="cc_dev_<SITE_SCOPED_KEY_FROM_SETTINGS>"
   export GATEWAY_ID="rpi5-gw-01"
   python RASPBERRY_PI_GATEWAY/gateway_service.py
   ```
   (Hardware requests authenticate directly with `X-Device-Key` on `POST /api/v1/telemetry/ingest` or `X-Gateway-Key` on batch sync.)

### Option B — Self-Hosted Docker Compose
```bash
cp .env.production.example .env
# Edit .env with unique >=32-char JWT_SECRET_KEY, DEVICE_API_KEY, BOOTSTRAP_ADMIN_PASSWORD, CORS_ORIGINS, and Gmail/Telegram keys
docker compose up -d --build
curl -fsS http://127.0.0.1:8000/health
```
- **Local Development Run (Real Hardware Mode)**:
```powershell
.\start-dev.ps1
```

---

## 5. RSSI Zone Localization, Digital Tag-Board Muster & Incident Black-Box

- **Anchor Triangulation Payload**: Smart Helmet packets may include `"anchor_rssi_map": {"node_1_portal": -92, "node_3_deep_face": -63}` and `"lora_snr"` alongside `"lora_rssi"` so the backend assigns underground sector zones (`Portal / Zone A`, `Mid-Shaft / Zone B`, `Deep Face / Zone C`, or `Surface Mustered`) even where GPS does not penetrate rock.
- **Digital Tag-Board Muster (`GET /api/v1/ops/muster`)**: Tracks `active_underground_count`, `surface_mustered_count`, `unaccounted_count`, `evacuation_active`, cumulative **15-min STEL / 8-hr TWA** gas exposure dose percentages, and physiological **Heat-Fatigue Score (0–100)**.
- **Incident Black-Box (`GET /api/v1/ops/incident-blackbox`)**: Automatically preserves the 10-minute pre-incident timeline of telemetry packets, XAI drivers, localized zone, and cumulative dose whenever any node escalates to `CRITICAL`.
