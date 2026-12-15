# CORE CUTTERS — EasyEDA 2-Layer PCB Blueprint & Field Hardware Guide

This guide documents the **JLCPCB-ready 2-layer FR-4 PCB layout (`< 100 mm x 100 mm`)**, verified pin-by-pin netlists matching the repo firmware (`firmware/node1_esp32/node1_esp32.ino`, `firmware/node2_esp32/node2_esp32.ino`, `ESP32_NODE1_FIRMWARE/include/pin_map.h`), Smart Helmet / Vest HRI wiring, Bill of Materials (BOM), and pre-power multimeter safety checklist.

---

## 1. PCB Stackup, Dimensions & Layout Rules (EasyEDA / JLCPCB)

- **Board Dimensions**: `96.0 mm × 84.0 mm` (fits under JLCPCB promotional `100 mm × 100 mm` tier).
- **Layers & Copper**: 2-Layer FR-4 (`1.6 mm` thickness, `1 oz` / `35 µm` copper, ENIG or HASL lead-free, Tenting Vias).
- **Trace Widths**:
  - `5V` & `GND` high-current rails (MQ heater coils, buzzer): **`0.80 mm – 1.20 mm`** (`32–47 mil`)
  - `3.3V` logic power rail: **`0.50 mm`** (`20 mil`)
  - SPI (`LoRa RA-02`), I²C (`MPU6050`/`MAX30102`), ADC1 & digital signal traces: **`0.25 mm`** (`10 mil`)
- **Ground Plane**: Solid copper pour on Bottom Layer (`GND`) stitched with `0.3 mm / 0.6 mm` vias around ESP32 RF shield, LoRa module, and power entry.
- **RF & Antenna Keep-Out Zone**:
  - Leave **zero copper / no ground pour** beneath the ESP32 PCB Wi-Fi/BLE meander antenna (`≥ 15 mm` overhang at board edge) AND around the **LoRa RA-02 (433 MHz)** u.FL / SMA edge feed (`≥ 8 mm` clearance).
- **Power Decoupling**:
  - Place `100 µF` electrolytic (low-ESR) + `0.1 µF` X7R ceramic across BOTH `5V/GND` (MQ heaters + ultrasonic rail) and `3.3V/GND` (ESP32 + LoRa RA-02 + HX711 + MPU6050) within `5 mm` of module VCC pins.

---

## 2. Tunnel Node 1 — Structural & Multi-Gas Netlist (`ESP32-WROOM-32`)

Matches `firmware/node1_esp32/node1_esp32.ino` and `ESP32_NODE1_FIRMWARE/include/pin_map.h` (conflict-free LoRa RA-02 + Ultrasonic + ADC1 routing):

| Subsystem | Sensor / Module | Net / Pin Signal | ESP32 GPIO | Protection / Conditioning Circuit |
|---|---|---|---:|---|
| **LoRa RF** | LoRa RA-02 / SX1262 (433 MHz, 3.3V) | `LORA_NSS` (CS) | `GPIO 5` | Conflict-free SPI CS (`TRIG` moved to non-strapping `GPIO 27`) |
| **LoRa RF** | LoRa RA-02 / SX1262 SPI Bus | `SCK / MISO / MOSI / RST / DIO0` | `18 / 19 / 23 / 14 / 26` (or variant header) | Dedicated `3.3V` LDO + `100 µF + 0.1 µF` decoupling (never power RA-02/SX1262 from 5V); `GPIO 13` ECHO keeps SPI bus clean |
| **Methane** | MQ-4 / TGS2610-E00 Analog Out | `MQ4_ADC` | `GPIO 34` (ADC1_CH6) | Input-only ADC1 (Wi-Fi safe); `100 nF` RC filter + series `1 kΩ` protection (`5V -> 3.3V` clamp if analog swings `> 3.3V`) |
| **Air Quality** | MQ-135 Analog Out | `MQ135_ADC` | `GPIO 35` (ADC1_CH7) | Input-only ADC1; heater powered from isolated `5V` bus |
| **Flammable / CO** | MQ-2 / ZE16B-CO / Electrochem O₂ | `MQ2_ADC` / `UART_RX` | `GPIO 32` (ADC1_CH4) | ADC1 channel (never use ADC2 pins while Wi-Fi active); calibrate to `ppm`/`%` before gas dosing |
| **Microseismic** | Piezo Ceramic Disc | `PIEZO_ADC` | `GPIO 33` (ADC1_CH5) | **`1 MΩ` parallel bleed resistor + `3.3V` Zener clamp (`BZX84C3V3`)** to GND to protect ESP32 ADC from high-voltage shock transients |
| **Ultrasonic** | HC-SR04 / JSN-SR04T | `US_TRIG` | `GPIO 27` | Non-strapping `3.3V` CMOS output trigger (moved off `GPIO 12` flash-voltage strapping pin) |
| **Ultrasonic** | HC-SR04 / JSN-SR04T | `US_ECHO_DIV` | `GPIO 13` | Non-strapping `GPIO 13` via **`5V -> 3.3V` resistive divider**: `1 kΩ` series from ECHO + `2 kΩ` to GND (`V_out = 5V * 2 / 3 = 3.33V`) |
| **Load / Strain** | HX711 + Load Cell | `HX711_DT / SCK` | `GPIO 16 / 17` | Check ESP32 WROVER PSRAM conflict before enabling (`CC_GPIO_16_17_RESERVED`); power HX711 at `3.3V` |
| **Tilt** | SW-520D Tilt Switch | `SW520D_TILT` | `GPIO 25` | Non-strapping GPIO with `INPUT_PULLUP` + `100 nF` debounce capacitor to GND |
| **6-Axis IMU** | MPU6050 | `I2C_SDA / I2C_SCL` | `GPIO 21 / GPIO 22` | `4.7 kΩ` pull-ups to `3.3V` |
| **Temp / RH / Baro** | BME280 / DHT11 (Optional) | `I2C / DHT11_DATA` | `GPIO 21/22` or `GPIO 4` | `4.7 kΩ–10 kΩ` pull-up to `3.3V` |
| **HRI Output** | Status LED | `STAT_LED` | `GPIO 2` | `330 Ω` current-limiting resistor |
| **HRI Output** | Local Warning Buzzer | `BUZZER_DRV` | `GPIO 26` (or `15` rev-1) | `2N2222` / `S8050` NPN low-side driver + `1N4148` flyback diode across active buzzer |

---

## 3. Tunnel Node 2 — Underground Drift Gas Netlist (`ESP32-WROOM-32`)

Matches `firmware/node2_esp32/node2_esp32.ino`:
- `GPIO 5`: LoRa RA-02 / SX1262 `NSS` (`3.3V`, TDMA slot `[500..950 ms]` synchronized via Raspberry Pi 5 Gateway `SYNC_BEACON`)
- `GPIO 34`: `MQ2_ADC` (ADC1 input-only)
- `GPIO 2`: Local hazard LED (`330 Ω` series resistor)
- `GPIO 15`: Local warning buzzer transistor driver
- `DHT11`: Intentionally unpopulated — firmware emits `temp_c: null, humidity_pct: null` so backend logs `SENSOR_OFFLINE` / `NOT_INSTALLED` cleanly without zero-coercion.

---

## 4. Wearable Miner HRI Node — Smart Helmet (`ESP32-S3`) & Smart Vest

| Module | Link / Pin | Net / Interface | Purpose |
|---|---|---|---|
| **Smart Helmet MCU** | `ESP32-S3-WROOM-1` | USB-C + `3.7V 2500mAh` LiPo (`TP4056` + **`TPS63020` Buck-Boost `3.3V`**) + `SX1262` LoRa | Full `3.0–4.2V` LiPo regulation (replaces `AMS1117-3.3V` whose ~1.2V dropout brownouts on 1S cells); wearable gas (`MQ-136`/`MQ-7`/`MQ-4`), IMU fall + LoRa HRI node |
| **Smart Vest Biometrics** | `Wired I2C` (4-pin JST-GH) or `BLE 5.0` (`ESP32-C3` / `nRF52840`) | `I2C_SDA (GPIO 8)` / `I2C_SCL (GPIO 9)` + `4.7 kΩ` pull-ups | `MAX30102` (Heart Rate BPM & SpO2 %) + `MLX90614` / `DS18B20` body temp |
| **Fall / Impact Guard** | `MPU6050` | Shared `I2C` (`0x68`) + `INT` | Impact + post-impact inactivity triggers `fall_detected: true` |
| **Emergency SOS Button** | Momentary Tactile Switch | `GPIO 0` (`INPUT_PULLUP`, active LOW + hardware `100 nF` debounce) | Rising edge / press interrupt triggers immediate `sos_pressed: true` |
| **Helmet HRI Feedback** | `90 dB` Piezo + High-Brightness Red LED | Transistor low-side drivers + `330 Ω` LED resistor | Activated locally on gas/fall/SOS OR remotely via `EVACUATE_BUZZER` / `LED_STROBE_WARN` |

---

## 5. Compact Bill of Materials (Per Tunnel Node 1 PCB)

| Qty | Reference | Part / Value | Purpose |
|---:|---|---|---|
| 1 | `BAT1` | `12V 5200mAh` Li-ion Battery Pack | Primary underground / tunnel node reserve supply |
| 1 | `U1` | ESP32-WROOM-32 DevKitC (38-pin footprint) | Main MCU + Wi-Fi |
| 1 | `U2` | LoRa RA-02 SX1278 / SX1262 (`433 MHz`, `3.3V`) + Spring/SMA antenna | Underground RF mesh link |
| 1 | `U3` | Dual-Stage Buck/LDO (`12V -> 5V` for MQ/Ultrasonic + `5V -> 3.3V` for MCU/LoRa/I2C) | Clean dual `5V` heater (`TGS2610-E00`, `ZE16B-CO`, `O2`, `MQ-4/7/136`) + `3.3V` logic rails |
| 4 | `C1..C4` | `100 µF / 16V` Electrolytic + `0.1 µF` ceramic (`0805`) | Power rail bulk & RF decoupling |
| 2 | `R1, R2` | `1 kΩ` & `2 kΩ` (`1%`, `0805`) | `5V -> 3.3V` HC-SR04 ECHO voltage divider |
| 2 | `R3, D1` | `1 MΩ` (`0805`) + `3.3V` Zener diode (`BZX84C3V3`) | Piezo bleed & overvoltage ADC clamp |
| 1 | `Q1, D2, R4` | `2N2222` NPN + `1N4148` + `1 kΩ` base resistor | Low-side driver for local warning buzzer |
| 1 set | `J1..J8` | JST-XH `2.54 mm` keyed headers | Screw-locked field sensor harnesses (MQ4/135/2, SR04, HX711, MPU6050, Piezo, SW520D) |

---

## 6. Pre-Power Multimeter Safety Checklist (Before Plugging ESP32 or Battery)

1. **Continuity / Short Check**: With power disconnected, measure `3.3V` to `GND` and `5V` to `GND` — verify **no dead short** (`> 500 Ω` typical resistance).
2. **LoRa Supply Check**: Verify LoRa RA-02 `VCC` socket pin reads `3.25V – 3.35V` (NEVER `5V`) before inserting the module.
3. **Ultrasonic ECHO Divider Check**: Inject `5.0V` test onto `ECHO` pad (with ESP32 unplugged) and verify `US_ECHO_DIV` reads **`<= 3.35V`** (`1 kΩ / 2 kΩ`).
4. **Piezo Clamp Check**: Verify `1 MΩ` resistance across Piezo input and Zener diode cathode connected to `GPIO 33`, anode to `GND`.
5. **Strapping Pins**: `US_TRIG` (`GPIO 27`) and `US_ECHO_DIV` (`GPIO 13`) are safe non-strapping pins (`GPIO 12` left unconnected so internal flash stays cleanly at `3.3V`); `GPIO 15` / `GPIO 26` buzzer base resistor (`1 kΩ`) prevents unintended boot strapping lock.
6. **MQ Pre-Heat Warmup**: Power `MQ-4`, `MQ-2`, `MQ-135` heaters at stable `5.0V` for at least `120–300 s` before running **Clean-Air Zero Calibration** in the dashboard (`POST /api/v1/devices/nodes/{node_id}/calibrate`).
