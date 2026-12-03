/*
 * CORE CUTTERS — Node 2 Firmware (ESP32 Environmental & Gas Monitoring Node)
 * Supports missing DHT11 natively: set DHT11_AVAILABLE to true once replaced.
 * While false, sends null for temp_c and humidity_pct so backend classifies SENSOR_OFFLINE.
 */

#include <WiFi.h>
#include <HTTPClient.h>

#define USE_SERIAL_BRIDGE 0

const char* WIFI_SSID     = "YOUR_WIFI_SSID";
const char* WIFI_PASS     = "YOUR_WIFI_PASSWORD";
const char* INGEST_URL    = "http://192.168.1.100:8000/api/v1/telemetry/ingest";
const char* DEVICE_KEY    = "REPLACE_WITH_UNIQUE_DEVICE_API_KEY";

const int PIN_MQ2         = 34;
const int PIN_LED         = 2;
const int PIN_BUZZER      = 15;

unsigned long lastSendMs = 0;
const unsigned long SAMPLE_INTERVAL_MS = 2500;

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
  if (millis() - lastSendMs < SAMPLE_INTERVAL_MS) return;
  lastSendMs = millis();

  int mq2 = analogRead(PIN_MQ2);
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
