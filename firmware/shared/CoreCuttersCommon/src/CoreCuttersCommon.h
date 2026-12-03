#pragma once

#include <Arduino.h>
#include <ArduinoJson.h>

namespace CoreCutters {

struct NodeConfig {
  const char* nodeId;
  const char* organisationId;
  const char* siteId;
  const char* gatewayId;
  const char* firmwareVersion;
  const char* wifiSsid;
  const char* wifiPassword;
  const char* mqttHost;
  uint16_t mqttPort;
  const char* mqttUsername;
  const char* mqttPassword;
  const char* mqttRootCa;
  bool pinMapApproved;
};

void begin(const NodeConfig& config);
void loop();
void publishTelemetry(JsonDocument& packet, uint32_t sequence);
uint32_t samplingIntervalMs();

}
