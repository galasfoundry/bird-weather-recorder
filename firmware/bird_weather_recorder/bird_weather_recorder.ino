// SPDX-License-Identifier: MIT
// Bird weather recorder, phase 1.
// Records four INMP441 microphones and a BME280 onto the SD card.
// Upload is disabled. See docs/FLASHING.md.

#include "scheduler.h"

void setup() {
  bwr_setup();
}

void loop() {
  bwr_loop();
}
