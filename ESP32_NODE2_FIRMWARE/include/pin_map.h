#pragma once

// No Node 2 GPIOs are assigned until its exact board and wiring are verified.
// RF & Power design notes: LoRa RA-02 / SX1262 (433 MHz, 3.3V) NSS on GPIO 5 using gateway-beacon synced
// TDMA slot 500..950ms (relative to SYNC_BEACON, not unsynced free-running millis());
// 100 uF + 0.1 uF decoupling capacitors on power rails; DHT11 remains unpopulated (SENSOR_OFFLINE).
#ifndef CORE_CUTTERS_PINMAP_APPROVED
#define CORE_CUTTERS_PINMAP_APPROVED 0
#endif

#define PIN_MQ2 (-1)
#define PIN_LED (-1)
#define PIN_BUZZER_DRIVER (-1)

#if CORE_CUTTERS_PINMAP_APPROVED && (PIN_MQ2 < 0 || PIN_LED < 0 || PIN_BUZZER_DRIVER < 0)
#error "Assign and electrically verify all Node 2 pins before enabling the pin map."
#endif
