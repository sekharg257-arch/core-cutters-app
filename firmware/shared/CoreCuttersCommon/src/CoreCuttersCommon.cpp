#include "CoreCuttersCommon.h"

#include <MQTT.h>
#include <WiFi.h>
#include <WiFiClientSecure.h>
#include <time.h>

namespace CoreCutters {
namespace {

NodeConfig settings{};
WiFiClientSecure tlsClient;
MQTTClient mqtt(4096);
String topicRoot;
String heartbeatTopic;
String configTopic;
String ackTopic;
String clientId;
String bootNonce;
uint32_t intervalMs = 2500;
uint32_t nextWifiAttempt = 0;
uint32_t nextMqttAttempt = 0;
uint32_t nextHeartbeat = 0;
bool ntpStarted = false;
bool configurationReady = false;

String makeTopic(const char* leaf) {
  return topicRoot + "/" + leaf;
}

bool validIdentity(const char* value) {
  return value != nullptr && value[0] != '\0';
}

bool timeAvailable() {
  return time(nullptr) >= 1700000000;
}

String utcTimestamp() {
  time_t now = time(nullptr);
  struct tm utc {};
  gmtime_r(&now, &utc);
  char value[25];
  strftime(value, sizeof(value), "%Y-%m-%dT%H:%M:%SZ", &utc);
  return String(value);
}

void onMessage(String& topic, String& payload) {
  if (topic != configTopic) return;
  JsonDocument command;
  if (deserializeJson(command, payload) != DeserializationError::Ok) return;
  const char* commandId = command["command_id"] | "";
  uint32_t requested = command["sampling_interval_ms"] | 0U;
  bool accepted = requested >= 1000 && requested <= 60000 && commandId[0] != '\0';
  if (accepted) intervalMs = requested;

  JsonDocument ack;
  ack["command_id"] = commandId;
  ack["status"] = accepted ? "APPLIED" : "REJECTED";
  ack["sampling_interval_ms"] = intervalMs;
  String body;
  serializeJson(ack, body);
  if (mqtt.connected()) mqtt.publish(ackTopic, body, false, 1);
}

void connectMqtt() {
  if (mqtt.connected() || WiFi.status() != WL_CONNECTED || millis() < nextMqttAttempt) return;
  nextMqttAttempt = millis() + 5000;
  if (!configurationReady || settings.mqttHost[0] == '\0' ||
      settings.mqttUsername[0] == '\0' || settings.mqttPassword[0] == '\0' ||
      settings.mqttRootCa[0] == '\0') {
    Serial.println("MQTT not configured: host, credentials, and trusted CA are required.");
    return;
  }
  if (mqtt.connect(clientId.c_str(), settings.mqttUsername, settings.mqttPassword)) {
    mqtt.subscribe(configTopic, 1);
    Serial.println("Authenticated MQTT connection established.");
  } else {
    Serial.printf("MQTT connection failed, status=%d\n", mqtt.lastError());
  }
}

void sendHeartbeat() {
  if (!mqtt.connected() || millis() < nextHeartbeat) return;
  nextHeartbeat = millis() + 30000;
  JsonDocument heartbeat;
  heartbeat["node_id"] = settings.nodeId;
  heartbeat["firmware_version"] = settings.firmwareVersion;
  heartbeat["status"] = settings.pinMapApproved ? "ONLINE" : "PIN_MAP_UNAPPROVED";
  heartbeat["timestamp"] = timeAvailable() ? utcTimestamp() : "";
  String body;
  serializeJson(heartbeat, body);
  mqtt.publish(heartbeatTopic, body, false, 1);
}

}

void begin(const NodeConfig& config) {
  settings = config;
  mqtt.begin(settings.mqttHost, settings.mqttPort, tlsClient);
  mqtt.onMessage(onMessage);
  mqtt.setKeepAlive(30);
  topicRoot = String("core-cutters/") + settings.organisationId + "/" +
              settings.siteId + "/" + settings.gatewayId + "/" + settings.nodeId;
  heartbeatTopic = makeTopic("heartbeat");
  configTopic = makeTopic("config");
  ackTopic = makeTopic("ack");
  const uint64_t mac = ESP.getEfuseMac();
  char suffix[24];
  snprintf(suffix, sizeof(suffix), "%012llx-%08lx",
           static_cast<unsigned long long>(mac & 0xFFFFFFFFFFFFULL),
           static_cast<unsigned long>(esp_random()));
  bootNonce = suffix;
  clientId = String("core-cutters-") + settings.nodeId + "-" + bootNonce;
  if (settings.mqttRootCa != nullptr && settings.mqttRootCa[0] != '\0') {
    tlsClient.setCACert(settings.mqttRootCa);
  }
  tlsClient.setTimeout(1500);
  configurationReady = validIdentity(settings.organisationId) &&
                       validIdentity(settings.siteId) &&
                       validIdentity(settings.gatewayId) &&
                       validIdentity(settings.nodeId);
  if (settings.wifiSsid != nullptr && settings.wifiSsid[0] != '\0') {
    WiFi.mode(WIFI_STA);
    WiFi.begin(settings.wifiSsid, settings.wifiPassword);
    nextWifiAttempt = millis() + 10000;
  } else {
    Serial.println("Wi-Fi SSID is not configured; node remains disconnected.");
  }
}

void loop() {
  const uint32_t now = millis();
  if (WiFi.status() != WL_CONNECTED && settings.wifiSsid[0] != '\0' && now >= nextWifiAttempt) {
    nextWifiAttempt = now + 10000;
    WiFi.disconnect();
    WiFi.begin(settings.wifiSsid, settings.wifiPassword);
  }
  if (WiFi.status() == WL_CONNECTED && !ntpStarted) {
    configTime(0, 0, "pool.ntp.org", "time.nist.gov");
    ntpStarted = true;
  }
  connectMqtt();
  if (mqtt.connected()) mqtt.loop();
  sendHeartbeat();
}

void publishTelemetry(JsonDocument& packet, uint32_t sequence) {
  if (!settings.pinMapApproved || !mqtt.connected() || !timeAvailable()) return;
  packet["node_id"] = settings.nodeId;
  packet["packet_seq"] = sequence;
  packet["firmware_version"] = settings.firmwareVersion;
  packet["timestamp"] = utcTimestamp();
  packet["message_id"] = String(settings.nodeId) + "-" + bootNonce + "-" + String(sequence);
  String body;
  serializeJson(packet, body);
  if (body.length() > 3500) {
    Serial.println("Telemetry packet exceeds the configured MQTT payload limit.");
    return;
  }
  const int result = mqtt.publish(makeTopic("telemetry"), body, false, 1);
  if (result != 1) Serial.printf("Telemetry publish failed, result=%d\n", result);
}

uint32_t samplingIntervalMs() {
  return intervalMs;
}

}
