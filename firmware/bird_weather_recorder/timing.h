// SPDX-License-Identifier: MIT
// PIO clock divider for inmp441_x2.
// The program uses 3 PIO cycles per SCK and 64 SCK periods per frame,
// so the PIO clock is 192 * sample_rate. At 150 MHz and 16 kHz the divider
// is exactly 48 + 212/256. At 32 kHz it is exactly 24 + 106/256.
#pragma once

#include <stdint.h>

struct ClockDiv {
  uint16_t ipart;
  uint8_t fpart;
};

inline uint32_t pio_clock_hz(uint32_t sample_rate_hz) {
  return sample_rate_hz * 64u * 3u;
}

// Round sys/pio to the nearest 16.8 fixed-point divider.
// Returns false if the divider does not fit in 16 integer bits.
inline bool clock_div_for(uint32_t sys_hz, uint32_t sample_rate_hz, ClockDiv* out) {
  if (out == 0 || (sample_rate_hz != 16000u && sample_rate_hz != 32000u)) {
    return false;
  }
  uint32_t pio_hz = pio_clock_hz(sample_rate_hz);
  if (pio_hz == 0 || sys_hz < pio_hz) {
    return false;
  }
  uint64_t num = (uint64_t)sys_hz << 8;
  uint64_t fixed = (num + (pio_hz / 2u)) / pio_hz;
  if ((fixed >> 8) > 65535u) {
    return false;
  }
  out->ipart = (uint16_t)(fixed >> 8);
  out->fpart = (uint8_t)(fixed & 0xffu);
  return true;
}
