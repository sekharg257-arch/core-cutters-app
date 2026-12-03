#include <Arduino.h>
#include <CoreCuttersCommon.h>
#include "node_config.h"
#include "pin_map.h"

#if CORE_CUTTERS_PINMAP_APPROVED
namespace {
uint32_t packetSequence = 0;
uint32_t lastSample = 0;

void collectAndPublish() {
  JsonDocument packet;
  JsonObject readings = packet["readings"].to<JsonObject>();
  JsonArray sensors = packet["sensors"].to<JsonArray>();

  const int mq2 = analogRead(PIN_MQ2);
  readings["mq2_adc"] = mq2;
  JsonObject mq = sensors.add<JsonObject>();
  mq["sensor_id"] = "mq2_adc";
  mq["raw_value"] = mq2;
  mq["unit"] = "ADC_COUNTS";
  mq["health"] = mq2 == 0 || mq2 == 4095 ? "DEGRADED" : "GOOD";
  mq["calibration_status"] = "NOT_CALIBRATED";

  JsonObject dht = sensors.add<JsonObject>();
  dht["sensor_id"] = "dht11";
  dht["raw_value"] = nullptr;
  dht["unit"] = "";
  dht["health"] = "NOT_INSTALLED";
  dht["calibration_status"] = "NOT_APPLICABLE";

  digitalWrite(PIN_LED, LOW);
  digitalWrite(PIN_BUZZER_DRIVER, LOW);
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
  pinMode(PIN_LED, OUTPUT);
  pinMode(PIN_BUZZER_DRIVER, OUTPUT);
  digitalWrite(PIN_LED, LOW);
  digitalWrite(PIN_BUZZER_DRIVER, LOW);
#else
  Serial.println("Node 2 pin map is unassigned: no GPIO will be initialized or sampled.");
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
