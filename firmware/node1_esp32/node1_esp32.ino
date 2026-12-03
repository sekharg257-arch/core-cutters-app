/*
 * CORE CUTTERS — Node 1 Firmware (ESP32 Structural & Gas Monitoring Node)
 * Sends JSON telemetry to the Raspberry Pi 5 / FastAPI Gateway over Wi-Fi HTTP
 * (or prints JSON over Serial when USE_SERIAL_BRIDGE is enabled).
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

// ---- GPIO Pin Map (Verify against your soldered perfboard/PCB) ----
const int PIN_MQ4         = 34;  // ADC1
const int PIN_MQ135       = 35;  // ADC1
const int PIN_MQ2         = 32;  // ADC1
const int PIN_PIEZO       = 33;  // ADC1
const int PIN_SW520D      = 27;  // Tilt switch (INPUT_PULLUP)
const int PIN_TRIG        = 5;   // Ultrasonic TRIG
const int PIN_ECHO        = 18;  // Ultrasonic ECHO
const int PIN_LED         = 2;   // Status LED
const int PIN_BUZZER      = 15;  // Local warning buzzer

unsigned long lastSendMs = 0;
const unsigned long SAMPLE_INTERVAL_MS = 2500;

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
  if (millis() - lastSendMs < SAMPLE_INTERVAL_MS) return;
  lastSendMs = millis();

  int mq4   = analogRead(PIN_MQ4);
  int mq135 = analogRead(PIN_MQ135);
  int mq2   = analogRead(PIN_MQ2);
  int piezo = analogRead(PIN_PIEZO);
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
