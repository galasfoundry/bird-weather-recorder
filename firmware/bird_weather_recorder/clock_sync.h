// SPDX-License-Identifier: MIT
#pragma once

#include <stdint.h>
#include <time.h>

// Wi-Fi is used for NTP only. The radio is powered off afterwards.
// Never call sync or keepalive while a clip is being recorded.
class ClockSync {
 public:
  bool sync(const char* ssid, const char* password, const char* ntp_server, uint32_t timeout_ms);
  void radioOff();
  // Optional power-bank keep-alive. Off unless config says keepalive=wifi_scan.
  // Untested on hardware. Powers the radio, scans, then powers it off.
  bool keepalivePulse();
  bool timeValid() const { return time_valid_; }
  const char* status() const { return status_; }

 private:
  bool time_valid_ = false;
  char status_[96] = "NTP: not tried";
};
