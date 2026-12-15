#pragma once

// Provide deployment secrets via private build flags or untracked local header.
#ifndef CC_WIFI_SSID
#define CC_WIFI_SSID ""
#endif
#ifndef CC_WIFI_PASSWORD
#define CC_WIFI_PASSWORD ""
#endif
#ifndef CC_ORGANISATION_ID
#define CC_ORGANISATION_ID ""
#endif
#ifndef CC_SITE_ID
#define CC_SITE_ID ""
#endif
#ifndef CC_GATEWAY_ID
#define CC_GATEWAY_ID ""
#endif
#ifndef CC_MQTT_HOST
#define CC_MQTT_HOST ""
#endif
#ifndef CC_MQTT_USERNAME
#define CC_MQTT_USERNAME ""
#endif
#ifndef CC_MQTT_PASSWORD
#define CC_MQTT_PASSWORD ""
#endif
#ifndef CC_MQTT_ROOT_CA
#define CC_MQTT_ROOT_CA ""
#endif

#define CC_MQTT_PORT 8883
#define CC_NODE_ID "helmet_1"
#define CC_NODE_TYPE "wearable"
#define CC_WORKER_ID "W-01"
#define CC_WORKER_NAME "Shift Lead Miner"
#define CC_VEST_LINK_MODE "wired_i2c"
#define CC_FIRMWARE_VERSION "0.2.0"
