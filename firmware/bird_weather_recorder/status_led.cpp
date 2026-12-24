// SPDX-License-Identifier: MIT
#include "status_led.h"

#include <Arduino.h>

#include "pins.h"

void StatusLed::begin() {
  pinMode(PIN_STATUS_LED, OUTPUT);
  digitalWrite(PIN_STATUS_LED, LOW);
  mode_ = LED_IDLE;
  on_ = false;
  last_ms_ = millis();
}

void StatusLed::setMode(LedMode mode) {
  mode_ = mode;
  if (mode_ == LED_RECORD) {
    digitalWrite(PIN_STATUS_LED, HIGH);
    on_ = true;
  }
}

void StatusLed::tick() {
  if (mode_ == LED_RECORD) {
    digitalWrite(PIN_STATUS_LED, HIGH);
    return;
  }
  uint32_t period = (mode_ == LED_ERROR) ? 100u : 500u;
  uint32_t now = millis();
  if ((uint32_t)(now - last_ms_) < period) {
    return;
  }
  last_ms_ = now;
  on_ = !on_;
  digitalWrite(PIN_STATUS_LED, on_ ? HIGH : LOW);
}
