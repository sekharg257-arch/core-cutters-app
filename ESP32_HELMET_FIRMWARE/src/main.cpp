#include <Arduino.h>
#include <CoreCuttersCommon.h>
#include "node_config.h"
#include "pin_map.h"

// Wearable Smart Helmet (ESP32-S3-WROOM-1 + SX1262) + Smart Vest HRI Firmware
// TDMA Slot [1000..1900 ms] synchronized via Raspberry Pi 5 Gateway SYNC_BEACON, with CSMA fallback.
// Raw gas sensors emit ADC_COUNTS; calibrated ppm remains null until physical chamber calibration.

namespace {
volatile bool sosLatch = false;
bool remoteEvacBuzzer = false;
bool remoteLedStrobe = false;
bool remoteSosAcked = false;
uint32_t packetSequence = 0;
uint32_t lastSample = 0;

unsigned long superframeStartMs = 0;
bool beaconSynchronized = false;
constexpr unsigned long SUPERFRAME_MS = 2000;
constexpr unsigned long SLOT_START_MS = 1000;
constexpr unsigned long SLOT_END_MS = 1900;

void IRAM_ATTR onSosInterrupt() {
  sosLatch = true;
}

void applyHriCommand(const char* commandName) {
  if (!commandName) return;
  if (strcmp(commandName, "EVACUATE_BUZZER") == 0) {
    remoteEvacBuzzer = true;
    remoteLedStrobe = true;
  } else if (strcmp(commandName, "LED_STROBE_WARN") == 0) {
    remoteLedStrobe = true;
  } else if (strcmp(commandName, "ACK_SOS_RESCUE_DISPATCHED") == 0) {
    remoteSosAcked = true;
    remoteLedStrobe = true;
  } else if (strcmp(commandName, "SAFE_ALL_CLEAR") == 0) {
    remoteEvacBuzzer = false;
    remoteLedStrobe = false;
    remoteSosAcked = false;
    sosLatch = false;
  }
}

void waitWearableSlot() {
  if (beaconSynchronized) {
    unsigned long elapsed = millis() - superframeStartMs;
    unsigned long slotPos = elapsed % SUPERFRAME_MS;
    if (slotPos < SLOT_START_MS) {
      delay(SLOT_START_MS - slotPos);
    } else if (slotPos > SLOT_END_MS) {
      delay((SUPERFRAME_MS - slotPos) + SLOT_START_MS);
    }
  } else {
    delay((esp_random() % 180) + 20);
  }
}
}  // namespace

#if CORE_CUTTERS_PINMAP_APPROVED
#include <Adafruit_MPU6050.h>
#include <Adafruit_Sensor.h>
#include <DallasTemperature.h>
#include <MAX30105.h>
#include <OneWire.h>
#include <Wire.h>

namespace {
Adafruit_MPU6050 mpu;
MAX30105 max30102;
OneWire oneWire(PIN_VEST_DS18B20);
DallasTemperature bodyTempSensor(&oneWire);
bool mpuReady = false;
bool maxReady = false;

void collectAndPublishWearable() {
  JsonDocument packet;
  packet["node_type"] = CC_NODE_TYPE;
  JsonObject readings = packet["readings"].to<JsonObject>();

  readings["worker_id"] = CC_WORKER_ID;
  readings["worker_name"] = CC_WORKER_NAME;
  readings["vest_link_mode"] = CC_VEST_LINK_MODE;

  const int rawVbat = analogRead(PIN_HELMET_VBAT);
  const float vbatVolts = (rawVbat / 4095.0f) * 3.3f * 2.0f;
  const float batteryPct = constrain(((vbatVolts - 3.2f) / (4.2f - 3.2f)) * 100.0f, 0.0f, 100.0f);
  readings["helmet_battery_pct"] = batteryPct;

  readings["mq136_adc"] = analogRead(PIN_HELMET_MQ136);
  readings["mq7_adc"] = analogRead(PIN_HELMET_MQ7);
  readings["mq4_adc"] = analogRead(PIN_HELMET_MQ4);
  // Keep calibrated ppm fields null until physical calibration coefficients are verified
  readings["h2s_ppm"] = nullptr;
  readings["co_ppm"] = nullptr;
  readings["ch4_ppm"] = nullptr;

  bool fallDetected = false;
  if (mpuReady) {
    sensors_event_t acc, gyro, tempEv;
    mpu.getEvent(&acc, &gyro, &tempEv);
    const float accMagG = sqrtf(acc.acceleration.x * acc.acceleration.x +
                                acc.acceleration.y * acc.acceleration.y +
                                acc.acceleration.z * acc.acceleration.z) / 9.80665f;
    readings["accel_mag"] = accMagG;
    fallDetected = accMagG > 2.8f;
  } else {
    readings["accel_mag"] = nullptr;
  }

  const bool sosActive = sosLatch || (digitalRead(PIN_HELMET_SOS_BTN) == LOW);
  const bool localAlarm = sosActive || fallDetected || remoteEvacBuzzer;
  digitalWrite(PIN_HELMET_BUZZER, localAlarm ? HIGH : LOW);
  digitalWrite(PIN_HELMET_LED_RED, (localAlarm || remoteLedStrobe) ? HIGH : LOW);

  readings["fall_detected"] = fallDetected;
  readings["sos_pressed"] = sosActive;
  readings["local_alarm_active"] = localAlarm;
  readings["led_status"] = remoteSosAcked ? "RESCUE_ACK" : ((localAlarm || remoteLedStrobe) ? "STROBE_WARN" : "NORMAL");

  if (maxReady && max30102.getIR() > 50000) {
    readings["heart_rate_bpm"] = nullptr;  // Populate via verified beat-detection buffer in field build
    readings["spo2_pct"] = nullptr;
  } else {
    readings["heart_rate_bpm"] = nullptr;
    readings["spo2_pct"] = nullptr;
  }

  bodyTempSensor.requestTemperatures();
  const float bodyC = bodyTempSensor.getTempCByIndex(0);
  if (bodyC != DEVICE_DISCONNECTED_C && bodyC > 20.0f && bodyC < 45.0f) {
    readings["body_temp_c"] = bodyC;
  } else {
    readings["body_temp_c"] = nullptr;
  }

  waitWearableSlot();
  CoreCutters::publishTelemetry(packet, packetSequence++);
}
}  // namespace
#endif

void setup() {
  Serial.begin(115200);
  CoreCutters::begin({
    CC_NODE_ID, CC_ORGANISATION_ID, CC_SITE_ID, CC_GATEWAY_ID,
    CC_FIRMWARE_VERSION, CC_WIFI_SSID, CC_WIFI_PASSWORD, CC_MQTT_HOST,
    CC_MQTT_PORT, CC_MQTT_USERNAME, CC_MQTT_PASSWORD, CC_MQTT_ROOT_CA,
    CORE_CUTTERS_PINMAP_APPROVED != 0
  });

#if CORE_CUTTERS_PINMAP_APPROVED
  analogReadResolution(12);
  pinMode(PIN_HELMET_SOS_BTN, INPUT_PULLUP);
  attachInterrupt(digitalPinToInterrupt(PIN_HELMET_SOS_BTN), onSosInterrupt, FALLING);
  pinMode(PIN_HELMET_BUZZER, OUTPUT);
  pinMode(PIN_HELMET_LED_RED, OUTPUT);
  digitalWrite(PIN_HELMET_BUZZER, LOW);
  digitalWrite(PIN_HELMET_LED_RED, LOW);

  Wire.begin(PIN_HELMET_I2C_SDA, PIN_HELMET_I2C_SCL);
  mpuReady = mpu.begin();
  maxReady = max30102.begin(Wire, I2C_SPEED_FAST);
  bodyTempSensor.begin();
#else
  Serial.println("Helmet pin map unapproved: GPIO sampling disabled (set CORE_CUTTERS_PINMAP_APPROVED=1 after bench check).");
#endif
}

void loop() {
  CoreCutters::loop();
  if (Serial.available()) {
    String line = Serial.readStringUntil('\n');
    line.trim();
    if (line.indexOf("\"SYNC_BEACON\"") >= 0) {
      superframeStartMs = millis();
      beaconSynchronized = true;
    } else if (line.indexOf("EVACUATE_BUZZER") >= 0) {
      applyHriCommand("EVACUATE_BUZZER");
    } else if (line.indexOf("LED_STROBE_WARN") >= 0) {
      applyHriCommand("LED_STROBE_WARN");
    } else if (line.indexOf("ACK_SOS_RESCUE_DISPATCHED") >= 0) {
      applyHriCommand("ACK_SOS_RESCUE_DISPATCHED");
    } else if (line.indexOf("SAFE_ALL_CLEAR") >= 0) {
      applyHriCommand("SAFE_ALL_CLEAR");
    }
  }
#if CORE_CUTTERS_PINMAP_APPROVED
  const uint32_t now = millis();
  if (now - lastSample >= CoreCutters::samplingIntervalMs()) {
    lastSample = now;
    collectAndPublishWearable();
  }
#else
  delay(10);
#endif
}
