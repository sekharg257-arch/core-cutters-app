# CORE CUTTERS — Real Hardware & Production Deployment Runbook

CORE CUTTERS runs strictly in **real-hardware ingestion mode** (`SIM_ENABLED_ON_START=false`).  
No synthetic packets or mock inbox entries are injected on startup; nodes remain `OFFLINE — WAITING FOR HARDWARE TELEMETRY` until authentic ESP32 / Raspberry Pi 5 gateway packets arrive via `POST /api/v1/telemetry/ingest` authenticated with `X-Device-Key`.

---

## 1. Flash ESP32 Node 1 & Node 2 Firmware

### Node 1 — Surface / Tunnel Face Structural & Gas (`firmware/node1_esp32/node1_esp32.ino`)
- **Channels**: `mq4_adc` (GPIO 34), `mq135_adc` (GPIO 35), `mq2_adc` (GPIO 32), `piezo_adc` (GPIO 33), `sw520d_tilt` (GPIO 27), Ultrasonic HC-SR04 (`TRIG` GPIO 12, `ECHO` GPIO 18 via 1 kΩ / 2 kΩ 5V→3.3V divider), LoRa RA-02 (`NSS` GPIO 5, TDMA slot `[0..450ms]`), Status LED (GPIO 2), Buzzer (GPIO 15).
- **PlatformIO alternative**: `ESP32_NODE1_FIRMWARE/` (`pio run -t upload`).

### Node 2 — Underground Drift Gas (`firmware/node2_esp32/node2_esp32.ino`)
- **Channels**: `mq2_adc` (GPIO 34), LoRa RA-02 (`NSS` GPIO 5, TDMA slot `[500..950ms]`), Status LED (GPIO 2), Buzzer (GPIO 15). Missing DHT11 sends `null` for `temp_c` / `humidity_pct` so the backend accurately classifies it as `SENSOR_OFFLINE`.
- **PlatformIO alternative**: `ESP32_NODE2_FIRMWARE/` (`pio run -t upload`).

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

## 4. Production Deployment (Docker Compose / Cloud)

```bash
cp .env.production.example .env
# Edit .env with unique >=32-char JWT_SECRET_KEY, DEVICE_API_KEY, BOOTSTRAP_ADMIN_PASSWORD, CORS_ORIGINS, and Gmail/Telegram keys
docker compose up -d --build
curl -fsS http://127.0.0.1:8000/health
```
- **Render**: Use `render.yaml` (`SIM_ENABLED_ON_START=false`, `ENVIRONMENT=production`, managed PostgreSQL, `/health` probe).
- **Local Development Run (Real Hardware Mode)**:
```powershell
.\start-dev.ps1
```
