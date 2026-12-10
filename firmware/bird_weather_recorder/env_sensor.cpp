// SPDX-License-Identifier: MIT
#include "env_sensor.h"

#include <Arduino.h>
#include <Wire.h>
#include <Adafruit_BME280.h>

#include "pins.h"

static Adafruit_BME280 g_bme;
static const uint8_t kChipReg = 0xD0;

static uint8_t read_chip_id(uint8_t addr) {
  Wire.beginTransmission(addr);
  Wire.write(kChipReg);
  if (Wire.endTransmission(false) != 0) {
    return 0;
  }
  if (Wire.requestFrom(addr, (uint8_t)1) != 1) {
    return 0;
  }
  return Wire.read();
}

bool EnvSensor::begin(int address_mode) {
  ok_ = false;
  address_ = 0;
  chip_id_ = 0;
  Wire.setSDA(PIN_BME_SDA);
  Wire.setSCL(PIN_BME_SCL);
  Wire.begin();
  Wire.setClock(100000);

  uint8_t candidates[2];
  int n = 0;
  if (address_mode == 0x76 || address_mode == 0x77) {
    candidates[n++] = (uint8_t)address_mode;
  } else {
    // Cheap breakouts are often 0x76 (SDO tied to GND). Probe that first.
    candidates[n++] = 0x76;
    candidates[n++] = 0x77;
  }

  for (int i = 0; i < n; ++i) {
    uint8_t id = read_chip_id(candidates[i]);
    if (id == 0 || id == 0xFF) {
      continue;
    }
    address_ = candidates[i];
    chip_id_ = id;
    break;
  }
  if (address_ == 0) {
    return false;
  }
  // Adafruit begin() rejects anything that is not chip id 0x60.
  // A BMP280 (0x58) is reported and left unused.
  if (chip_id_ != 0x60) {
    return false;
  }
  if (!g_bme.begin(address_, &Wire)) {
    ok_ = false;
    return false;
  }
  g_bme.setSampling(Adafruit_BME280::MODE_FORCED,
                    Adafruit_BME280::SAMPLING_X2,
                    Adafruit_BME280::SAMPLING_X16,
                    Adafruit_BME280::SAMPLING_X1,
                    Adafruit_BME280::FILTER_OFF,
                    Adafruit_BME280::STANDBY_MS_1000);
  ok_ = true;
  return true;
}

bool EnvSensor::read(float* temp_c, float* pressure_hpa, float* humidity_pct) {
  if (!ok_) {
    return false;
  }
  if (!g_bme.takeForcedMeasurement()) {
    return false;
  }
  float t = g_bme.readTemperature();
  float p = g_bme.readPressure() / 100.0f;
  float h = g_bme.readHumidity();
  if (!(p > 300.0f && p < 1200.0f)) {
    return false;
  }
  if (temp_c) {
    *temp_c = t;
  }
  if (pressure_hpa) {
    *pressure_hpa = p;
  }
  if (humidity_pct) {
    *humidity_pct = h;
  }
  return true;
}
