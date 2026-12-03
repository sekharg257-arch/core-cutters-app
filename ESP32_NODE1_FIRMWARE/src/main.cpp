#include <Arduino.h>
#include <CoreCuttersCommon.h>
#include "node_config.h"
#include "pin_map.h"

#if CORE_CUTTERS_PINMAP_APPROVED
#include <Adafruit_MPU6050.h>
#include <Adafruit_Sensor.h>
#include <DHT.h>
#include <HX711.h>
#include <Wire.h>

namespace {
DHT dht(PIN_DHT11, DHT11);
Adafruit_MPU6050 mpu;
HX711 hx711;
bool mpuReady = false;
uint32_t packetSequence = 0;
uint32_t lastSample = 0;

void addSensor(JsonArray sensors, const char* id, JsonVariantConst value,
               const char* unit, const char* health, const char* calibration) {
  JsonObject sensor = sensors.add<JsonObject>();
  sensor["sensor_id"] = id;
  if (value.isNull()) sensor["raw_value"] = nullptr;
  else sensor["raw_value"] = value;
  sensor["unit"] = unit;
  sensor["health"] = health;
  sensor["calibration_status"] = calibration;
}

void addRaw(JsonObject readings, JsonArray sensors, const char* id,
            const char* unit, int pin, const char* calibration) {
  const int value = analogRead(pin);
  readings[id] = value;
  addSensor(sensors, id, JsonVariantConst(readings[id]), unit,
            value == 0 || value == 4095 ? "DEGRADED" : "GOOD", calibration);
}

void collectAndPublish() {
  JsonDocument packet;
  JsonObject readings = packet["readings"].to<JsonObject>();
  JsonArray sensors = packet["sensors"].to<JsonArray>();

  addRaw(readings, sensors, "mq4_adc", "ADC_COUNTS", PIN_MQ4, "NOT_CALIBRATED");
  addRaw(readings, sensors, "mq135_adc", "ADC_COUNTS", PIN_MQ135, "NOT_CALIBRATED");
  addRaw(readings, sensors, "mq2_adc", "ADC_COUNTS", PIN_MQ2, "NOT_CALIBRATED");
  addRaw(readings, sensors, "piezo_adc", "ADC_COUNTS", PIN_PIEZO, "NOT_CALIBRATED");
  readings["tilt_detected"] = digitalRead(PIN_SW520D) == LOW;
  addSensor(sensors, "sw520d_tilt", JsonVariantConst(readings["tilt_detected"]),
            "boolean", "GOOD", "NOT_APPLICABLE");

  const float temperature = dht.readTemperature();
  const float humidity = dht.readHumidity();
  if (isfinite(temperature) && isfinite(humidity)) {
    readings["temp_c"] = temperature;
    readings["humidity_pct"] = humidity;
    addSensor(sensors, "dht11_temp", JsonVariantConst(readings["temp_c"]),
              "degC", "GOOD", "NOT_APPLICABLE");
    addSensor(sensors, "dht11_humidity", JsonVariantConst(readings["humidity_pct"]),
              "percent", "GOOD", "NOT_APPLICABLE");
  } else {
    readings["temp_c"] = nullptr;
    readings["humidity_pct"] = nullptr;
    addSensor(sensors, "dht11_temp", JsonVariantConst(readings["temp_c"]),
              "degC", "FAULT", "NOT_APPLICABLE");
  }

  if (mpuReady) {
    sensors_event_t acceleration, rotation, temperatureEvent;
    mpu.getEvent(&acceleration, &rotation, &temperatureEvent);
    readings["accel_x"] = acceleration.acceleration.x / 9.80665f;
    readings["accel_y"] = acceleration.acceleration.y / 9.80665f;
    readings["accel_z"] = acceleration.acceleration.z / 9.80665f;
    readings["gyro_x"] = rotation.gyro.x * 57.29578f;
    readings["gyro_y"] = rotation.gyro.y * 57.29578f;
    readings["gyro_z"] = rotation.gyro.z * 57.29578f;
    addSensor(sensors, "accel_x", JsonVariantConst(readings["accel_x"]), "g", "GOOD", "NOT_APPLICABLE");
    addSensor(sensors, "accel_y", JsonVariantConst(readings["accel_y"]), "g", "GOOD", "NOT_APPLICABLE");
    addSensor(sensors, "accel_z", JsonVariantConst(readings["accel_z"]), "g", "GOOD", "NOT_APPLICABLE");
    addSensor(sensors, "gyro_x", JsonVariantConst(readings["gyro_x"]), "deg_per_sec", "GOOD", "NOT_APPLICABLE");
    addSensor(sensors, "gyro_y", JsonVariantConst(readings["gyro_y"]), "deg_per_sec", "GOOD", "NOT_APPLICABLE");
    addSensor(sensors, "gyro_z", JsonVariantConst(readings["gyro_z"]), "deg_per_sec", "GOOD", "NOT_APPLICABLE");
  } else {
    addSensor(sensors, "mpu6050", JsonVariantConst(), "", "FAULT", "NOT_APPLICABLE");
  }

  if (hx711.is_ready()) {
    const long raw = hx711.read();
    readings["hx711_raw"] = raw;
    addSensor(sensors, "hx711_raw", JsonVariantConst(readings["hx711_raw"]),
              "COUNTS", "GOOD", "NOT_CALIBRATED");
  } else {
    readings["hx711_raw"] = nullptr;
    addSensor(sensors, "hx711_raw", JsonVariantConst(readings["hx711_raw"]),
              "COUNTS", "FAULT", "NOT_CALIBRATED");
  }

  digitalWrite(PIN_TRIG, LOW);
  delayMicroseconds(2);
  digitalWrite(PIN_TRIG, HIGH);
  delayMicroseconds(10);
  digitalWrite(PIN_TRIG, LOW);
  const unsigned long duration = pulseIn(PIN_ULTRASONIC_ECHO, HIGH, 30000);
  if (duration > 0) {
    readings["distance_cm"] = (duration * 0.0343f) / 2.0f;
    addSensor(sensors, "ultrasonic", JsonVariantConst(readings["distance_cm"]),
              "cm", "GOOD", "NOT_APPLICABLE");
  } else {
    readings["distance_cm"] = nullptr;
    addSensor(sensors, "ultrasonic", JsonVariantConst(readings["distance_cm"]),
              "cm", "FAULT", "NOT_APPLICABLE");
  }

  readings["led_state"] = false;
  readings["buzzer_state"] = false;
  CoreCutters::publishTelemetry(packet, packetSequence++);
}
}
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
  pinMode(PIN_SW520D, INPUT_PULLUP);
  pinMode(PIN_TRIG, OUTPUT);
  pinMode(PIN_ULTRASONIC_ECHO, INPUT);
  pinMode(PIN_LED, OUTPUT);
  pinMode(PIN_BUZZER_DRIVER, OUTPUT);
  digitalWrite(PIN_LED, LOW);
  digitalWrite(PIN_BUZZER_DRIVER, LOW);
  Wire.begin(PIN_MPU_SDA, PIN_MPU_SCL);
  dht.begin();
  mpuReady = mpu.begin();
  hx711.begin(PIN_HX711_DT, PIN_HX711_SCK);
  if (!mpuReady) Serial.println("MPU6050 unavailable; report will contain sensor fault.");
#else
  Serial.println("Pin map is unapproved: no GPIO will be initialized or sampled.");
#endif
}

void loop() {
  CoreCutters::loop();
#if CORE_CUTTERS_PINMAP_APPROVED
  const uint32_t now = millis();
  if (now - lastSample >= CoreCutters::samplingIntervalMs()) {
    lastSample = now;
    collectAndPublish();
  }
#else
  delay(10);
#endif
}
