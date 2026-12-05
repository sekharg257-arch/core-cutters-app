#pragma once

// User-proposed map only. Keep disabled until the exact board, PSRAM, module
// voltages, dividers, and power design have been checked and documented.
#ifndef CORE_CUTTERS_PINMAP_APPROVED
#define CORE_CUTTERS_PINMAP_APPROVED 0
#endif

#define PIN_MQ4 34
#define PIN_MQ135 35
#define PIN_MQ2 32
#define PIN_DHT11 4
#define PIN_SW520D 27
#define PIN_MPU_SDA 21
#define PIN_MPU_SCL 22
#define PIN_PIEZO 33
// LoRa RA-02 (433 MHz, 3.3V) NSS uses GPIO 5; Ultrasonic TRIG moved off GPIO 5 -> GPIO 12.
// ECHO line requires a 1 kOhm / 2 kOhm (5V -> 3.3V) resistive divider; supply rails use 100 uF + 0.1 uF caps.
#define PIN_LORA_NSS 5
#define PIN_HX711_DT 16
#define PIN_HX711_SCK 17
#define PIN_ULTRASONIC_TRIG 12
#define PIN_ULTRASONIC_ECHO 19
#define PIN_LED 25
#define PIN_BUZZER_DRIVER 26

#ifndef CC_GPIO_16_17_RESERVED
#define CC_GPIO_16_17_RESERVED 1
#endif

#if CORE_CUTTERS_PINMAP_APPROVED && CC_GPIO_16_17_RESERVED && \
    (PIN_HX711_DT == 16 || PIN_HX711_SCK == 17)
#error "Verify PSRAM and board routing, then set CC_GPIO_16_17_RESERVED=0 only if both pins are free."
#endif
