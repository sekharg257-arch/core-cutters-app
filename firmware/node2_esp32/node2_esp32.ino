/*
 * CORE CUTTERS — Node 2 Firmware (ESP32 Underground Roof Support & Gas Node)
 * Supports missing DHT11 natively: while unavailable, sends null for temp_c and humidity_pct
 * so backend strictly classifies DHT11 as SENSOR_OFFLINE (never coerces missing readings to 0).
 *
 * Electrical & RF Integrity Notes:
 * - Supply rails: 100 uF + 0.1 uF decoupling capacitors across 3.3V/GND & 5V/GND.
 * - LoRa RA-02 / SX1262 (433 MHz, 3.3V) NSS on GPIO 5; TDMA slot [500..950ms] aligned to Gateway SYNC_BEACON.
 * - EMA filtering (alpha = 0.25) suppresses single-frame ADC spikes while preserving pinned 0/4095 faults.
 */

#include <WiFi.h>
#include <HTTPClient.h>

#define USE_SERIAL_BRIDGE 0

const char* WIFI_SSID     = "YOUR_WIFI_SSID";
const char* WIFI_PASS     = "YOUR_WIFI_PASSWORD";
const char* INGEST_URL    = "http://192.168.1.100:8000/api/v1/telemetry/ingest";
const char* DEVICE_KEY    = "REPLACE_WITH_UNIQUE_DEVICE_API_KEY";

const int PIN_LORA_NSS    = 5;
const int PIN_MQ2         = 34;
const int PIN_LED         = 2;
const int PIN_BUZZER      = 15;

const float EMA_ALPHA = 0.25f;
bool emaReady = false;
float emaMq2 = 0.0f;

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

void setup() {
  Serial.begin(115200);
  pinMode(PIN_LED, OUTPUT);
  pinMode(PIN_BUZZER, OUTPUT);

#if !USE_SERIAL_BRIDGE
  WiFi.begin(WIFI_SSID, WIFI_PASS);
  while (WiFi.status() != WL_CONNECTED) {
    delay(500);
    Serial.print(".");
  }
  Serial.println("\nNode 2 WiFi connected.");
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
    // Beacon-aligned LoRa TDMA Node 2 slot: [500..950ms] relative to Gateway SYNC_BEACON
    if (tdmaSlot < 500UL || tdmaSlot >= 950UL) return;
  } else {
    delay(random(220, 420));
  }
  lastSendMs = nowMs;

  int rawMq2 = analogRead(PIN_MQ2);
  if (!emaReady) {
    emaMq2 = rawMq2;
    emaReady = true;
  } else {
    emaMq2 = EMA_ALPHA * rawMq2 + (1.0f - EMA_ALPHA) * emaMq2;
  }
  int mq2 = (rawMq2 == 0 || rawMq2 == 4095) ? rawMq2 : (int)roundf(emaMq2);
  bool alarmLocal = (mq2 > 2000);
  digitalWrite(PIN_LED, alarmLocal ? HIGH : LOW);
  digitalWrite(PIN_BUZZER, alarmLocal ? HIGH : LOW);

  String payload = "{";
  payload += "\"node_id\":\"node_2\",";
  payload += "\"is_simulated\":false,";
  payload += "\"readings\":{";
  payload += "\"mq2_adc\":" + String(mq2) + ",";
  // Add real DHT11 library readings before marking this sensor ACTIVE in the dashboard.
  payload += "\"temp_c\":null,\"humidity_pct\":null,";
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
