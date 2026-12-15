/*
 * CORE CUTTERS — Smart Helmet (ESP32-S3-WROOM-1 + SX1262 LoRa) & Smart Vest Standalone Sketch
 * Power Regulation: 1S LiPo (3.0-4.2V) -> TP4056 -> TPS63020 Buck-Boost 3.3V (no AMS1117 brownout)
 *
 * Pin Map:
 *   GPIO 4/5/6 : MQ-136 (H2S), MQ-7 (CO), MQ-4 (CH4) raw ADC1 (emits null ppm until chamber calibrated)
 *   GPIO 7     : LiPo VBAT 100k/100k divider
 *   GPIO 8/9   : I2C SDA/SCL (MPU6050 IMU + Smart Vest MAX30102 wired_i2c or BLE proxy)
 *   GPIO 0     : Momentary Emergency SOS Push-Button (INPUT_PULLUP, interrupt)
 *   GPIO 14/15 : 90dB Piezo Buzzer + High-Brightness Red Strobe LED
 *   GPIO 16    : Smart Vest DS18B20 body temperature 1-Wire
 *
 * TDMA Slot [1000..1900 ms] aligned via Raspberry Pi 5 Gateway SYNC_BEACON, with CSMA jitter fallback.
 */

#include <Arduino.h>
#include <Wire.h>

static const int PIN_MQ136 = 4;
static const int PIN_MQ7 = 5;
static const int PIN_MQ4 = 6;
static const int PIN_VBAT = 7;
static const int PIN_SDA = 8;
static const int PIN_SCL = 9;
static const int PIN_SOS = 0;
static const int PIN_BUZZER = 14;
static const int PIN_LED_RED = 15;

volatile bool sosPressedLatch = false;
bool remoteBuzzer = false;
bool remoteStrobe = false;
unsigned long superframeStartMs = 0;
bool beaconSynced = false;
uint32_t seqCounter = 0;

void IRAM_ATTR handleSosPress() {
  sosPressedLatch = true;
}

void processGatewayDownlink(const String& line) {
  if (line.indexOf("\"SYNC_BEACON\"") >= 0) {
    superframeStartMs = millis();
    beaconSynced = true;
  } else if (line.indexOf("EVACUATE_BUZZER") >= 0) {
    remoteBuzzer = true;
    remoteStrobe = true;
  } else if (line.indexOf("LED_STROBE_WARN") >= 0) {
    remoteStrobe = true;
  } else if (line.indexOf("ACK_SOS_RESCUE_DISPATCHED") >= 0) {
    remoteStrobe = true;
  } else if (line.indexOf("SAFE_ALL_CLEAR") >= 0) {
    remoteBuzzer = false;
    remoteStrobe = false;
    sosPressedLatch = false;
  }
}

void setup() {
  Serial.begin(115200);
  analogReadResolution(12);
  Wire.begin(PIN_SDA, PIN_SCL);
  pinMode(PIN_SOS, INPUT_PULLUP);
  attachInterrupt(digitalPinToInterrupt(PIN_SOS), handleSosPress, FALLING);
  pinMode(PIN_BUZZER, OUTPUT);
  pinMode(PIN_LED_RED, OUTPUT);
  digitalWrite(PIN_BUZZER, LOW);
  digitalWrite(PIN_LED_RED, LOW);
}

void loop() {
  while (Serial.available()) {
    String line = Serial.readStringUntil('\n');
    line.trim();
    if (line.length() > 0) processGatewayDownlink(line);
  }

  if (beaconSynced) {
    unsigned long pos = (millis() - superframeStartMs) % 2000UL;
    if (pos < 1000UL) delay(1000UL - pos);
    else if (pos > 1900UL) delay((2000UL - pos) + 1000UL);
  } else {
    delay((esp_random() % 180) + 20);
  }

  const int mq136Adc = analogRead(PIN_MQ136);
  const int mq7Adc = analogRead(PIN_MQ7);
  const int mq4Adc = analogRead(PIN_MQ4);
  const float vbat = (analogRead(PIN_VBAT) / 4095.0f) * 3.3f * 2.0f;
  const float batteryPct = constrain(((vbat - 3.2f) / 1.0f) * 100.0f, 0.0f, 100.0f);
  const bool sosActive = sosPressedLatch || (digitalRead(PIN_SOS) == LOW);
  const bool alarmOn = sosActive || remoteBuzzer;

  digitalWrite(PIN_BUZZER, alarmOn ? HIGH : LOW);
  digitalWrite(PIN_LED_RED, (alarmOn || remoteStrobe) ? HIGH : LOW);

  Serial.printf(
    "{\"node_id\":\"helmet_1\",\"node_type\":\"wearable\",\"packet_seq\":%lu,"
    "\"readings\":{\"worker_id\":\"W-01\",\"worker_name\":\"Shift Lead Miner\","
    "\"vest_link_mode\":\"wired_i2c\",\"helmet_battery_pct\":%.1f,"
    "\"mq136_adc\":%d,\"mq7_adc\":%d,\"mq4_adc\":%d,"
    "\"h2s_ppm\":null,\"co_ppm\":null,\"ch4_ppm\":null,"
    "\"fall_detected\":false,\"sos_pressed\":%s,\"local_alarm_active\":%s,"
    "\"heart_rate_bpm\":null,\"spo2_pct\":null,\"body_temp_c\":null}}\n",
    (unsigned long)(++seqCounter),
    batteryPct,
    mq136Adc,
    mq7Adc,
    mq4Adc,
    sosActive ? "true" : "false",
    alarmOn ? "true" : "false"
  );
  delay(2000);
}
