// SPDX-License-Identifier: MIT
#pragma once

#include <stdint.h>

// BME280 on I2C0. Forced mode, one conversion per call.
// Pressure x16, temperature x2, humidity x1, filter off.
class EnvSensor {
 public:
  bool begin(int address_mode);
  bool read(float* temp_c, float* pressure_hpa, float* humidity_pct);
  bool ok() const { return ok_; }
  uint8_t address() const { return address_; }
  uint8_t chipId() const { return chip_id_; }
  bool isBme280() const { return chip_id_ == 0x60; }

 private:
  bool ok_ = false;
  uint8_t address_ = 0;
  uint8_t chip_id_ = 0;
};
