#pragma once

// ESP32-S3-WROOM-1 Smart Helmet + Smart Vest Pin Map (CORE CUTTERS)
// Power rail: 1S LiPo (3.0-4.2V) -> TPS63020 Buck-Boost 3.3V (replaces AMS1117-3.3V).
// Keep CORE_CUTTERS_PINMAP_APPROVED=0 until physical Smart Helmet PCB continuity is signed off.

// Helmet Analog Gas Sensors (ADC1 channels safe with Wi-Fi / BLE active)
#define PIN_HELMET_MQ136 4   // H2S (ADC_COUNTS until chamber-calibrated)
#define PIN_HELMET_MQ7   5   // CO  (ADC_COUNTS until chamber-calibrated)
#define PIN_HELMET_MQ4   6   // CH4 (ADC_COUNTS until chamber-calibrated)
#define PIN_HELMET_VBAT  7   // 100k/100k LiPo voltage divider (ADC1)

// Shared I2C Bus (MPU6050 6-axis IMU + Smart Vest MAX30102 via 4-wire wired_i2c or BLE proxy)
#define PIN_HELMET_I2C_SDA 8
#define PIN_HELMET_I2C_SCL 9

// SX1262 LoRa 433 MHz Transceiver (SPI)
#define PIN_SX1262_NSS   10
#define PIN_SX1262_MOSI  11
#define PIN_SX1262_SCK   12
#define PIN_SX1262_MISO  13
#define PIN_SX1262_BUSY  17
#define PIN_SX1262_DIO1  18
#define PIN_SX1262_RST   21

// Local HRI Outputs & Smart Vest Body Temperature / SOS Input
#define PIN_HELMET_SOS_BTN   0   // Active-LOW momentary emergency SOS switch with 100nF debounce
#define PIN_HELMET_BUZZER   14   // 90dB piezo buzzer NPN transistor low-side driver
#define PIN_HELMET_LED_RED  15   // High-brightness red HRI warning strobe (330 ohm series resistor)
#define PIN_VEST_DS18B20    16   // Optional 1-Wire body temperature probe (4.7k pull-up)
