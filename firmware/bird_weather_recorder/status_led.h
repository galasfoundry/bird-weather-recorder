// SPDX-License-Identifier: MIT
#pragma once

#include <stdint.h>

enum LedMode {
  LED_IDLE = 0,     // slow blink
  LED_RECORD = 1,   // solid
  LED_ERROR = 2     // fast blink
};

class StatusLed {
 public:
  void begin();
  void setMode(LedMode mode);
  LedMode mode() const { return mode_; }
  void tick();

 private:
  LedMode mode_ = LED_IDLE;
  bool on_ = false;
  uint32_t last_ms_ = 0;
};
