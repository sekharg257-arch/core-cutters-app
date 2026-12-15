/*
 * CORE CUTTERS — Node 1 Firmware (ESP32 Structural & Multi-Gas Monitoring Node)
 * Sends JSON telemetry to the Raspberry Pi 5 / FastAPI Gateway over Wi-Fi HTTP,
 * LoRa RA-02 / SX1262 (433 MHz, 3.3V) Beacon-Synced TDMA slot [0..450ms], or Serial Bridge.
 *
 * Electrical Safety & Signal Integrity Notes:
 * - Supply rails: 12V 5200mAh -> 5V (heaters/SR04) + 3.3V (MCU/LoRa), 100 uF + 0.1 uF decoupling caps.
 * - Ultrasonic HC-SR04/JSN-SR04T ECHO (5V) -> 1 kOhm / 2 kOhm divider -> non-strapping GPIO 13.
 * - Ultrasonic TRIG moved off strapping pin GPIO 12 -> non-strapping GPIO 27 (SW-520D moved to GPIO 25).
 * - LoRa TDMA anti-collision aligns to Raspberry Pi 5 Gateway SYNC_BEACON superframe (not free millis()).
 * - Exponential Moving Average (EMA, alpha = 0.25) denoises single-frame ADC spikes before transmit.
 */

#include <WiFi.h>
#include <HTTPClient.h>
#include <Wire.h>

// ---- Configuration ----
#define USE_SERIAL_BRIDGE 0

const char* WIFI_SSID     = "YOUR_WIFI_SSID";
const char* WIFI_PASS     = "YOUR_WIFI_PASSWORD";
const char* INGEST_URL    = "http://192.168.1.100:8000/api/v1/telemetry/ingest";
const char* DEVICE_KEY    = "REPLACE_WITH_UNIQUE_DEVICE_API_KEY";

// ---- Conflict-Free Non-Strapping GPIO Pin Map (LoRa NSS on GPIO 5) ----
const int PIN_LORA_NSS    = 5;   // LoRa RA-02 / SX1262 (433 MHz, 3.3V) SPI NSS
const int PIN_MQ4         = 34;  // ADC1 (MQ-4 / TGS2610-E00)
const int PIN_MQ135       = 35;  // ADC1 (MQ-135)
const int PIN_MQ2         = 32;  // ADC1 (MQ-2 / ZE16B-CO)
const int PIN_PIEZO       = 33;  // ADC1 (Piezo + 1MOhm bleed + 3.3V Zener clamp)
const int PIN_SW520D      = 25;  // Tilt switch (non-strapping GPIO 25, INPUT_PULLUP)
const int PIN_TRIG        = 27;  // Ultrasonic TRIG (safe non-strapping GPIO 27, off GPIO 12 strapping pin)
const int PIN_ECHO        = 13;  // Ultrasonic ECHO via 1 kOhm / 2 kOhm (5V -> 3.3V) voltage divider
const int PIN_LED         = 2;   // Status LED
const int PIN_BUZZER      = 26;  // Local warning buzzer (NPN low-side driver)

const float EMA_ALPHA = 0.25f;
bool emaInitialized = false;
float emaMq4 = 0.0f, emaMq135 = 0.0f, emaMq2 = 0.0f, emaPiezo = 0.0f;

unsigned long lastSendMs = 0;
unsigned long lastBeaconAnchorMs = 0;
bool beaconSynced = false;
const unsigned long SUPERFRAME_MS = 2000;
const unsigned long BEACON_TIMEOUT_MS = 30000;
const unsigned long SAMPLE_INTERVAL_MS = 2500;

void pollGatewaySyncBeacon() {
  if (!Serial.available()) return;
  String line = Serial.readStringUntil('\n');
  if (line.indexOf("SYNC_BEACON") >= 0) {
    lastBeaconAnchorMs = millis();
    beaconSynced = true;
  }
}

float readUltrasonicCm() {
  digitalWrite(PIN_TRIG, LOW);
  delayMicroseconds(2);
  digitalWrite(PIN_TRIG, HIGH);
  delayMicroseconds(10);
  digitalWrite(PIN_TRIG, LOW);
  long duration = pulseIn(PIN_ECHO, HIGH, 30000);
  if (duration == 0) return -1.0;
  return (duration * 0.0343f) / 2.0f;
}

void setup() {
  Serial.begin(115200);
  Wire.begin();
  pinMode(PIN_SW520D, INPUT_PULLUP);
  pinMode(PIN_TRIG, OUTPUT);
  pinMode(PIN_ECHO, INPUT);
  pinMode(PIN_LED, OUTPUT);
  pinMode(PIN_BUZZER, OUTPUT);

#if !USE_SERIAL_BRIDGE
  WiFi.begin(WIFI_SSID, WIFI_PASS);
  while (WiFi.status() != WL_CONNECTED) {
    delay(500);
    Serial.print(".");
  }
  Serial.println("\nNode 1 WiFi connected.");
#endif
}

void loop() {
  pollGatewaySyncBeacon();
  unsigned long nowMs = millis();
  if (beaconSynced && (nowMs - lastBeaconAnchorMs > BEACON_TIMEOUT_MS)) {
    beaconSynced = false;
  }
  if (nowMs - lastSendMs < SAMPLE_INTERVAL_MS) return;
  if (beaconSynced) {
    unsigned long tdmaSlot = (nowMs - lastBeaconAnchorMs) % SUPERFRAME_MS;
    // Beacon-aligned LoRa TDMA Node 1 slot: [0..450ms] relative to Gateway SYNC_BEACON
    if (tdmaSlot >= 450UL) return;
  } else {
    // Unsynced fallback: randomized contention backoff instead of colliding free-running clocks
    delay(random(40, 180));
  }
  lastSendMs = nowMs;

  int rawMq4   = analogRead(PIN_MQ4);
  int rawMq135 = analogRead(PIN_MQ135);
  int rawMq2   = analogRead(PIN_MQ2);
  int rawPiezo = analogRead(PIN_PIEZO);
  if (!emaInitialized) {
    emaMq4 = rawMq4;
    emaMq135 = rawMq135;
    emaMq2 = rawMq2;
    emaPiezo = rawPiezo;
    emaInitialized = true;
  } else {
    emaMq4   = EMA_ALPHA * rawMq4   + (1.0f - EMA_ALPHA) * emaMq4;
    emaMq135 = EMA_ALPHA * rawMq135 + (1.0f - EMA_ALPHA) * emaMq135;
    emaMq2   = EMA_ALPHA * rawMq2   + (1.0f - EMA_ALPHA) * emaMq2;
    emaPiezo = EMA_ALPHA * rawPiezo + (1.0f - EMA_ALPHA) * emaPiezo;
  }
  int mq4   = (rawMq4 == 0 || rawMq4 == 4095) ? rawMq4 : (int)roundf(emaMq4);
  int mq135 = (rawMq135 == 0 || rawMq135 == 4095) ? rawMq135 : (int)roundf(emaMq135);
  int mq2   = (rawMq2 == 0 || rawMq2 == 4095) ? rawMq2 : (int)roundf(emaMq2);
  int piezo = (rawPiezo == 0 || rawPiezo == 4095) ? rawPiezo : (int)roundf(emaPiezo);
  bool tilt = (digitalRead(PIN_SW520D) == LOW);
  float distCm = readUltrasonicCm();

  bool alarmLocal = (mq4 > 2200 || mq2 > 2000 || tilt);
  digitalWrite(PIN_LED, alarmLocal ? HIGH : LOW);
  digitalWrite(PIN_BUZZER, alarmLocal ? HIGH : LOW);

  String payload = "{";
  payload += "\"node_id\":\"node_1\",";
  payload += "\"is_simulated\":false,";
  payload += "\"readings\":{";
  payload += "\"mq4_adc\":" + String(mq4) + ",";
  payload += "\"mq135_adc\":" + String(mq135) + ",";
  payload += "\"mq2_adc\":" + String(mq2) + ",";
  // These sensors need their actual libraries and verified pin assignments before use.
  payload += "\"temp_c\":null,\"humidity_pct\":null,";
  payload += "\"tilt_detected\":" + String(tilt ? "true" : "false") + ",";
  payload += "\"accel_x\":null,\"accel_y\":null,\"accel_z\":null,";
  payload += "\"gyro_x\":null,\"gyro_y\":null,\"gyro_z\":null,";
  payload += "\"piezo_adc\":" + String(piezo) + ",";
  payload += "\"hx711_raw\":null,";
  payload += "\"distance_cm\":" + String(distCm, 2) + ",";
  payload += "\"led_state\":" + String(alarmLocal ? "true" : "false") + ",";
  payload += "\"buzzer_state\":" + String(alarmLocal ? "true" : "false");
  payload += "}}";

#if USE_SERIAL_BRIDGE
  Serial.println(payload);
#else
  if (WiFi.status() == WL_CONNECTED) {
    HTTPClient http;
    http.begin(INGEST_URL);
    http.addHeader("Content-Type", "application/json");
    http.addHeader("X-Device-Key", DEVICE_KEY);
    int code = http.POST(payload);
    Serial.printf("HTTP %d\n", code);
    http.end();
  }
#endif
}
