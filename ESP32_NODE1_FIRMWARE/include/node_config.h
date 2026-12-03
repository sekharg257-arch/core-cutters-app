#pragma once

// Provide these through a private build environment or local, untracked config.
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
#define CC_NODE_ID "node_1"
#define CC_FIRMWARE_VERSION "0.1.0"
