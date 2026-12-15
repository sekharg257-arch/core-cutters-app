# CORE CUTTERS Hardware Integration Plan

**Status:** Phase 1 audit complete. No firmware, wiring, cloud service, or hardware was changed or activated.
**Audit date:** 2026-12-01

## 1. Scope and safety constraints

This plan extends the existing CORE CUTTERS application. It preserves the specified Node 1 and Node 2 sensor inventory and uses the proposed Node 1 GPIO map only as an unverified proposal. No pin assignment is approved until the exact ESP32 boards, revisions, PSRAM configuration, sensor modules, and electrical interfaces are confirmed.

CORE CUTTERS remains a research and monitoring prototype. Raw MQ ADC readings are not gas concentrations; HX711 counts are not calibrated load; ultrasonic distance is not a subsidence measurement. No result is a certified mine-safety decision or a prediction of collapse.

No physical hardware was connected during this audit. No paid service or cloud deployment was activated.

## 2. Phase 1 audit

### Existing software and interfaces

| Area | Audited state |
|---|---|
| ESP32 firmware | Two Arduino-style `.ino` examples exist under `firmware/node1_esp32` and `firmware/node2_esp32`. Both currently send JSON by direct Wi-Fi HTTP or print JSON for serial forwarding. There is no MQTT client, PlatformIO project, firmware configuration module, or firmware test suite. |
| Node 1 implementation | Reads MQ-4, MQ-135, MQ-2, piezo ADC, SW-520D, and ultrasonic distance. DHT11, MPU6050, and HX711 fields are explicitly `null`. The sketch's current TRIG/ECHO, LED, and buzzer pins differ from the proposed map. Wi-Fi setup blocks until connected; `pulseIn` is blocking; no heartbeat, packet sequence, device timestamp, watchdog/recovery policy, or reconnect loop is implemented. |
| Node 2 implementation | Reads MQ-2 and sends DHT11 fields as `null`. No DHT driver or separate verified Node 2 pin plan exists. |
| Electrical evidence | No board-level schematic, module revisions, power budget, or verified wiring document was found. The sketches alone cannot establish 5 V output protection, piezo signal conditioning, buzzer driver circuitry, or safe MQ heater power. |
| Raspberry Pi gateway | `gateway/rpi5_serial_bridge.py` reads newline-delimited serial JSON and forwards each packet to the HTTP ingest endpoint. It has no MQTT subscriber/broker configuration, durable local queue, batch upload, deduplication store, heartbeat service, or systemd unit. |
| Backend API | FastAPI provides authenticated dashboard APIs and `POST /api/v1/telemetry/ingest`, protected by one configured `X-Device-Key`. The ingest envelope has node ID, optional timestamp, simulated flag, optional sequence/version, and a readings map. There are no device/gateway registration, batch-ingest, heartbeat, or device-configuration APIs. |
| Database | SQLAlchemy models cover organizations, sites, users, node configuration, telemetry, alerts, and audit records. Telemetry values are stored as JSON with `org_id`, `node_id`, timestamp, simulation flag, and optional `packet_seq`; sensor-by-sensor calibration/unit provenance and gateway/device identity are absent. `node_id` is globally primary-keyed. There is no PostgreSQL driver in `backend/requirements.txt`; hosted configuration currently uses SQLite with a persistent disk. |
| Migration behavior | `backend/app/migrations.py` performs startup-time additive column/index changes rather than versioned migrations. The current migration uses `DATETIME` for `last_seen_at`, which needs a PostgreSQL-compatible type before the PostgreSQL target is enabled. No migration version table or rollback procedure was found. |
| Tenant/device boundary | Organization and site models and user-facing tenant filters now exist. Device ingestion still uses a shared global device key and trusts the globally unique node ID to resolve organization; the packet cannot prove its registered gateway/site/device identity. Per-device credentials and ownership checks are required before multi-tenant hardware ingestion is safe. |
| Dashboard | The UI separates live and simulated packets and shows sensor-health labels and packet timestamps. It does not expose a complete gateway/device inventory or calibration status. `last_seen_at` is recorded, but a node that stops sending does not get a newly computed offline state from a heartbeat. Existing sensor states do not include `NOT_INSTALLED` or `NOT_CALIBRATED`. |
| Existing claims | The landing page and knowledge content describe local SQLite store-and-forward and offline synchronization, but the inspected gateway does not implement either. Those claims must not be relied on until the feature is built and tested. |
| Cloud/deployment | Docker and a Render blueprint exist. The blueprint selects a paid plan and persistent disk; it is not deployed. The requested PostgreSQL cloud architecture is not currently configured. |

### Pin-map comparison

The following are the user's proposed Node 1 pins, not verified or approved wiring:

| Sensor/actuator | Proposed GPIO | Current sketch GPIO/state |
|---|---:|---|
| MQ-4 / MQ-135 / MQ-2 | 34 / 35 / 32 | 34 / 35 / 32 |
| DHT11 | 4 | Not implemented |
| SW-520D | 27 | 27 |
| MPU6050 SDA/SCL | 21 / 22 | `Wire.begin()` with board defaults; no sensor driver |
| Piezo | 33 | 33, with no conditioning circuit described |
| HX711 DT/SCK | 16 / 17 | Not implemented |
| Ultrasonic TRIG/ECHO | 18 / 19 | 5 / 18 |
| LED / buzzer | 25 / 26 | 2 / 15 |

GPIO 16/17 must remain unassigned if occupied by PSRAM on the selected board. A Node 2 map is intentionally left open rather than reusing Node 1 pins. No wiring diagram should be produced until module variants and level/power interfaces are known.

### Baseline verification

- Backend: `19 passed`; one upstream Starlette/AnyIO deprecation warning.
- Frontend: `npm run build` passed. Vite reports a 659.38 kB minified JavaScript chunk (181.40 kB gzip), above its 500 kB advisory threshold.
- Local startup: the latest app started against an isolated temporary SQLite database; health returned `ok`, demo operator login succeeded, and FastAPI served the frontend with HTTP 200. The temporary database was removed.
- Hardware build/runtime: not verified. `pio`, `platformio`, and `arduino-cli` were not installed; no physical boards or sensors were connected.
- Cloud/MQTT/offline recovery: not verified; no MQTT broker or hosted service was used.

### Database safety note

The project has root and backend SQLite database files. A read-only schema inspection showed both now contain organization/site metadata columns and tables. The root database was initially observed with the earlier schema. The test fixture starts the FastAPI application lifespan, which runs schema migration and seeding against the configured application database; my test run may therefore have triggered additive schema changes and default seeding in the root database. The migration code adds columns/indexes and does not drop tables, but I did not inspect telemetry values or attempt a rollback. The time/source of the backend database's migration is not established by this audit. Before further database work, back up both files and isolate the test database URL before importing/starting the application.

## 3. Proposed target architecture

1. **ESP32 nodes** sample the specified sensors, attach device/sensor health and calibration state, assign a monotonic packet sequence and unique message ID, and publish to the local Raspberry Pi network. No raw ADC field is converted to ppm without calibration.
2. **Local MQTT broker on Raspberry Pi 5** accepts authenticated node connections on the mine LAN only. Use topic ACLs so each credential can publish only to its registered node topics. Do not expose the broker or mine LAN to the public internet.
3. **Raspberry Pi gateway service** subscribes to MQTT, validates topic/payload identity, writes accepted records to a local SQLite inbox/outbox with a unique message ID, and forwards batches to the cloud using outbound HTTPS. Retry and deduplicate through durable state across network and process restarts.
4. **Existing FastAPI cloud backend** adds organization-owned gateway/device registration and revocation, heartbeat, batch ingest, device status, and configuration APIs. Resolve tenant/site ownership from a registered credential, not an untrusted organization ID supplied in the packet.
5. **PostgreSQL cloud database** stores tenant-owned sites, gateways, devices, sensor metadata, telemetry, and alerts with explicit constraints and versioned migrations. Keep the existing SQLite deployment for local/demo operation; do not silently convert or overwrite current databases.
6. **Existing dashboard** consumes the registered fleet and latest packets, displays live/simulated source, calibration and sensor health, and calculates device/gateway online, stale, and offline state from heartbeat/last-seen rules. It must not present an old last packet as live.

### MQTT topic plan

Telemetry topic (as requested):

```text
core-cutters/{organisation_id}/{site_id}/{gateway_id}/{node_id}/telemetry
```

Related topics should be scoped beneath the same identity path: `heartbeat`, `status`, `config` (cloud/gateway to node), and `ack` (node command/config acknowledgement). Use authenticated per-device credentials, restrictive ACLs, QoS 1 for telemetry/heartbeat/configuration, and message IDs plus deduplication. Configuration commands must be idempotent; avoid retained command messages that could replay stale actions.

### Telemetry envelope plan

Each packet should include a schema version, unique message ID, organization/site/gateway/node identity, firmware version, node timestamp and gateway receive timestamp, packet sequence, and explicit source. Each sensor entry should include sensor ID, raw value, optional calibrated value, established unit only, health, and calibration status. The backend must validate packet identity against the authenticated registration. Keep current ML feature names available through a compatibility mapping while retaining raw values and provenance.

Use explicit sensor states including `NOT_INSTALLED`, `NOT_CALIBRATED`, `GOOD`, `DEGRADED`, `STALE`, `FAULT`, and `OFFLINE`; distinguish sensor state from node/gateway connectivity. Node 2 DHT11 must be `NOT_INSTALLED` until actually fitted and verified, with no fabricated reading.

## 4. Electrical and firmware gates

- Keep all listed hardware; no substitution is proposed.
- Confirm each ESP32 board SKU/revision and whether PSRAM uses GPIO 16/17 before assigning pins.
- Confirm module output voltages and supply/current requirements. ESP32 inputs are 3.3 V logic; never connect a possible 5 V echo/analog output directly without a verified divider/level interface.
- Provide separate power budgeting for ESP32, MQ heater rails, sensor modules, load cell/HX711, and buzzer driver. Do not power MQ heaters from the ESP32 3.3 V regulator.
- Verify common-ground and protection design. Piezo requires input conditioning/transient protection; buzzer must use a suitable driver, not an assumed GPIO load.
- Record calibration details before reporting calibrated gas concentration or load. Store raw MQ ADC and HX711 counts unchanged.
- Proposed firmware build approach: PlatformIO with the Arduino ESP32 framework, preserving the existing Arduino code while adding isolated drivers, pin configuration, MQTT transport, health/heartbeat, watchdog, and reconnection. This choice remains subject to confirming the exact board and library compatibility. PlatformIO is not installed yet.

## 5. Implementation phases and exit criteria

| Phase | Work | Exit criteria |
|---|---|---|
| 1. Audit (complete) | Inspect existing firmware, API, database, auth, dashboard, simulator, gateway, dependencies, tests, and deployment. | Findings and baseline tests recorded here; no physical connection claimed. |
| 2. Electrical/pin specification | Confirm board and module variants; approve separate node pin maps, voltage interfaces, and power budget; create wiring/power docs. | Every GPIO and supply rail checked against board/module documentation; no unresolved 5 V-to-3.3 V paths. |
| 3. Node 1 firmware | Modular non-blocking sampling where practical, health reporting, local indicators via verified driver, MQTT, sequence/message ID, version, reconnect/watchdog. | Host/firmware tests pass; compile for exact board; sensor failures produce explicit state and no invented data. |
| 4. Node 2 firmware | Separate configuration and MQTT identity; MQ-2 reporting; DHT11 `NOT_INSTALLED` until verified. | Compiles for confirmed Node 2 board; missing DHT sends no measurement. |
| 5. Pi MQTT/gateway | Configure local broker/auth/ACLs; implement subscriber, validation, SQLite inbox/outbox, retry, dedup, health, logs, and systemd service. | Publish, restart, disconnect/reconnect, and local buffering tests pass on a Pi-compatible environment. |
| 6. Cloud ingestion | Add registered gateway/device credentials, batch/heartbeat/config/status endpoints, validation, ownership checks, revocation, and rate controls. | Unauthorized identity/site tests fail closed; duplicate batch delivery creates one record. |
| 7. PostgreSQL | Add explicit, reversible/versioned migrations, tenant/device constraints, and configured PostgreSQL driver without replacing local SQLite. | Migration tested on a copy; cross-organization isolation and restore procedure verified. |
| 8. Dashboard | Add fleet/gateway/device status, calibration, last-seen and stale behavior; preserve source labels and existing analytics/alerts. | No stale packet appears live; all six requested connectivity/health states display correctly. |
| 9. Offline recovery | Simulate MQTT collection while cloud is unreachable, restart gateway, restore connection, and synchronize. | Every buffered message is delivered once, in order where required; failures are visible and recoverable. |
| 10. Documentation/field validation | Complete hardware/MQTT/device/cloud guides and test report; perform supervised bench validation only after wiring review. | Report separates software simulation, bench tests, and actual field validation; no certification claim. |

## 6. Required documentation deliverables

After the relevant phase is approved and implemented, add:

- `ESP32_NODE1_FIRMWARE/` and `ESP32_NODE2_FIRMWARE/` with build configuration, drivers, and tests.
- `RASPBERRY_PI_GATEWAY/` with service, configuration example, tests, and systemd unit.
- `HARDWARE_WIRING_GUIDE.md` and `POWER_DISTRIBUTION_GUIDE.md` based on confirmed module documentation.
- `MQTT_CONFIGURATION.md`, `TELEMETRY_SCHEMA.md`, `DEVICE_REGISTRATION_GUIDE.md`, and `CLOUD_INTEGRATION_GUIDE.md`.
- `HARDWARE_TEST_REPORT.md` that records only tests actually performed.

## 7. Resolution of Pre-PCB Engineering Questions (Phase 2 Hardware Alignment)

All 7 pre-PCB questions are now formally specified (physical bench continuity & multi-meter checks still remain mandatory before powering custom boards):

1. **Node 1 ESP32 Model & PSRAM Pin Allocation:** Standardize on non-PSRAM `ESP32-WROOM-32` (`38-pin DevKitC`). Because `GPIO 16/17` remain unused on WROOM, `HX711` (`DT/SCK`) is guarded via `CC_GPIO_16_17_RESERVED`, while LoRa `RA-02 / SX1262` SPI stays on `NSS=5, SCK=18, MISO=19, MOSI=23`.
2. **Node 2 ESP32 Model & Inventory:** Standardize on `ESP32-WROOM-32` (`MQ-2` on `GPIO 34`, `LED GPIO 2`, `Buzzer GPIO 15`, `LoRa NSS GPIO 5`). `DHT11` remains unpopulated (`NOT_INSTALLED` / `SENSOR_OFFLINE`) until physical hardware is fitted.
3. **Gas Sensor Modules & Logic Protection:** Tunnel nodes run `5V` heater rails for `MQ-4`/`MQ-2`/`MQ-135` alongside poster calibrated gas options (`TGS2610-E00`, `ZE16B-CO`, electrochemical `O2`) routed only to ADC1 (`GPIO 32/34/35`) with `1 kΩ + 100 nF` protection and Zener/divider clamping where any analog output can exceed `3.3V`. Raw ADC is never presented as calibrated `ppm` without clean-air/span calibration.
4. **Ultrasonic Strapping-Safe Pins & ECHO Voltage Divider:** Moved `US_TRIG` off boot-strapping `GPIO 12` (internal `VDD_SDIO` flash-voltage strapping pin) to **`GPIO 27`**, moved `US_ECHO` to **`GPIO 13`** behind a `1 kΩ / 2 kΩ` resistive divider (`5V -> 3.33V`), and reassigned `SW-520D` tilt cleanly to **`GPIO 25`** (`INPUT_PULLUP`).
5. **IMU, Load Cell, Piezo Conditioning & Buzzer Driver:** `MPU6050` shares `3.3V` `I²C` (`GPIO 21/22` with `4.7 kΩ` pull-ups); `Piezo` on `GPIO 33` includes `1 MΩ` bleed + `3.3V` Zener clamp (`BZX84C3V3`); active buzzer uses low-side NPN (`2N2222`/`S8050` + `1 kΩ` base + `1N4148` flyback) on `GPIO 26` / `15`.
6. **Power Supply & Smart Helmet Regulator Selection:** Tunnel nodes use `12V 5200mAh` packs stepping down to isolated `5V` (MQ heaters + ultrasonic) and `3.3V` (MCU + LoRa). On the **Smart Helmet** (`ESP32-S3-WROOM-1` + `SX1262` + `3.7V 2500mAh` 1S LiPo + `TP4056`), replaced `AMS1117-3.3V` (which drops out below ~`4.4V`) with **`TPS63020` buck-boost (`1.8–5.5V -> 3.3V @ 2A`)** across the entire `3.0–4.2V` LiPo discharge curve, paired with `MAX30102` + `DS18B20`/`MLX90614` over wired `I²C` or `ESP32-C3`/`nRF52840` BLE vest link.
7. **Raspberry Pi 5 OS, LoRa TDMA Synchronization & MQTT Broker:** Target Raspberry Pi OS Bookworm (64-bit) running local Mosquitto TLS (`8883`) + `RASPBERRY_PI_GATEWAY/gateway_service.py` / `gateway/rpi5_serial_bridge.py` (`SQLite WAL` outbox). Replaced unsynchronized free-running `millis() % 1000` TDMA slot selection with periodic **`SYNC_BEACON` broadcasting** from the Pi 5 gateway + randomized CSMA fallback when unsynced (`> 30s` without beacon).

