// SPDX-License-Identifier: MIT
#include "clock_sync.h"

#include <Arduino.h>
#include <WiFi.h>
#include <WiFiNTP.h>

#include <stdio.h>
#include <string.h>

namespace {
bool sane_time(time_t now) {
  // 2024-01-01 through 2036-01-01. waitSet() only checks a much older floor.
  return now >= (time_t)1704067200 && now < (time_t)2082758400;
}

void format_status(char* dst, int cap, const char* text) {
  snprintf(dst, (size_t)cap, "%s", text);
}
}  // namespace

bool ClockSync::sync(const char* ssid, const char* password, const char* ntp_server,
                     uint32_t timeout_ms) {
  time_valid_ = false;
  if (!ssid || ssid[0] == 0) {
    format_status(status_, sizeof(status_), "NTP: skipped (no ssid in config.txt)");
    return false;
  }
  WiFi.mode(WIFI_STA);
  WiFi.begin(ssid, password ? password : "");
  uint32_t start = millis();
  while (!WiFi.connected() && (uint32_t)(millis() - start) < 20000u) {
    delay(200);
  }
  if (!WiFi.connected()) {
    format_status(status_, sizeof(status_), "NTP: Wi-Fi did not connect");
    radioOff();
    return false;
  }
  const char* server = (ntp_server && ntp_server[0]) ? ntp_server : "pool.ntp.org";
  NTP.begin(server, "time.nist.gov");
  bool waited = NTP.waitSet(timeout_ms);
  time_t now = time(nullptr);
  time_valid_ = waited && sane_time(now);
  if (time_valid_) {
    format_status(status_, sizeof(status_), "NTP: ok");
  } else if (!waited) {
    format_status(status_, sizeof(status_), "NTP: timed out");
  } else {
    format_status(status_, sizeof(status_), "NTP: clock not sane");
  }
  radioOff();
  return time_valid_;
}

void ClockSync::radioOff() {
  WiFi.powerOff();
}

bool ClockSync::keepalivePulse() {
  // powerOn(false) brings the chip up without joining the network.
  if (!WiFi.powerOn(false, 15000)) {
    format_status(status_, sizeof(status_), "keepalive: radio did not power on");
    return false;
  }
  WiFi.mode(WIFI_STA);
  WiFi.scanNetworks(false);
  radioOff();
  return true;
}
