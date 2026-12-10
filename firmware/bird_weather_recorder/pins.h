// SPDX-License-Identifier: MIT
// Provisional pin map for the Pico 2 W. Confirmed in docs/WIRING.md.
// Do not use GP23, GP24, GP25 or GP29: those belong to the wireless chip.
#pragma once

static const int PIN_BME_SDA = 4;
static const int PIN_BME_SCL = 5;
static const int PIN_MIC_SCK = 10;     // PIO side-set bit 0. WS must be this + 1.
static const int PIN_MIC_WS = 11;      // PIO side-set bit 1.
static const int PIN_MIC_DATA0 = 12;   // Mics 0 and 1. DATA1 must be this + 1.
static const int PIN_MIC_DATA1 = 13;   // Mics 2 and 3.
static const int PIN_SD_MISO = 16;
static const int PIN_SD_CS = 17;
static const int PIN_SD_SCK = 18;
static const int PIN_SD_MOSI = 19;
// Not PIN_LED: the core defines that as the wireless-chip LED (WL_GPIO0).
static const int PIN_STATUS_LED = 20;
