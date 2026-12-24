// SPDX-License-Identifier: MIT
#include <stdio.h>
#include <string.h>

#include "config_parse.h"

static int g_fails = 0;

static void expect_true(bool cond, const char* msg) {
  if (!cond) {
    fprintf(stderr, "FAIL %s\n", msg);
    g_fails++;
  }
}

int main() {
  const char* text =
      "# comment\n"
      "\n"
      "  device_id  =  garden-1  \n"
      "ssid = TestNet\n"
      "password = abc#def\n"
      "unknown_key = 1\n"
      "sample_rate_hz = 99999\n"
      "record_seconds = 1000\n"
      "period_seconds = 10\n"
      "upload = on\n"
      "mic_power = always_on\n"
      "bme_address = 0x76\n"
      "array_spacing_m = 0.20\n";

  BwrConfig cfg;
  char warnings[BWR_WARN_LEN];
  bwr_parse_config(text, &cfg, warnings, BWR_WARN_LEN);
  expect_true(strcmp(cfg.device_id, "garden-1") == 0, "device id trimmed");
  expect_true(strcmp(cfg.ssid, "TestNet") == 0, "ssid");
  expect_true(strcmp(cfg.password, "abc#def") == 0, "password keeps hash");
  expect_true(cfg.sample_rate_hz == 16000, "bad sample rate falls back");
  expect_true(cfg.record_seconds == 60 && cfg.period_seconds == 600, "bad duty cycle falls back");
  expect_true(cfg.upload_requested == 1, "upload request is recorded");
  expect_true(cfg.mic_power == BWR_MIC_ALWAYS_ON, "mic power");
  expect_true(cfg.bme_address == 0x76, "bme address");
  expect_true(cfg.array_spacing_mm == 200, "spacing 0.20 m");
  expect_true(strstr(warnings, "unknown key") != nullptr, "unknown key warned");
  expect_true(strstr(warnings, "sample_rate") != nullptr, "sample rate warned");
  expect_true(strstr(warnings, "upload") != nullptr, "upload warned");

  char echo[800];
  bwr_config_echo(&cfg, echo, sizeof(echo));
  expect_true(strstr(echo, "abc#def") == nullptr, "echo hides password");
  expect_true(strstr(echo, "password=(not shown)") != nullptr, "echo says password hidden");
  expect_true(strstr(echo, "upload=off") != nullptr, "echo says upload off");
  expect_true(strstr(echo, "device_id=garden-1") != nullptr, "echo has id");

  // Missing keys keep defaults. Comments and blank lines do not matter.
  bwr_parse_config("# only a comment\n\n", &cfg, warnings, BWR_WARN_LEN);
  BwrConfig defaults = bwr_config_defaults();
  expect_true(strcmp(cfg.device_id, defaults.device_id) == 0, "default id");
  expect_true(cfg.record_seconds == 60, "default record");
  expect_true(cfg.period_seconds == 600, "default period");
  expect_true(cfg.sample_rate_hz == 16000, "default rate");
  expect_true(cfg.mic_power == BWR_MIC_STANDBY, "default standby");
  expect_true(cfg.keepalive == BWR_KEEPALIVE_OFF, "default keepalive");
  expect_true(cfg.password[0] == 0, "default empty password");
  expect_true(cfg.upload_requested == 0, "default upload off");

  bwr_parse_config("device_id = bad id!\nkeepalive = wifi_scan\ninput_sync_bypass = 1\n", &cfg,
                   warnings, BWR_WARN_LEN);
  expect_true(strcmp(cfg.device_id, "badid") == 0, "id sanitised");
  expect_true(cfg.keepalive == BWR_KEEPALIVE_WIFI_SCAN, "keepalive");
  expect_true(cfg.input_sync_bypass == 1, "sync bypass");

  bwr_parse_config("record_seconds = no\n", &cfg, warnings, BWR_WARN_LEN);
  expect_true(cfg.record_seconds == 60, "non-numeric record falls back");
  expect_true(strstr(warnings, "record_seconds") != nullptr, "non-numeric warned");

  if (g_fails) {
    fprintf(stderr, "%d failures\n", g_fails);
    return 1;
  }
  printf("config parser ok\n");
  return 0;
}
