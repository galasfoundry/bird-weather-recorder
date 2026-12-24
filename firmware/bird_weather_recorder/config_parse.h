// SPDX-License-Identifier: MIT
// config.txt parser. No Arduino types, so the host test can compile it.
#pragma once

#include <ctype.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>

enum {
  BWR_ID_LEN = 16,
  BWR_SSID_LEN = 32,
  BWR_PASS_LEN = 63,
  BWR_COUNTRY_LEN = 3,
  BWR_HOST_LEN = 63,
  BWR_WARN_LEN = 640
};

enum BwrMicPower {
  BWR_MIC_STANDBY = 0,
  BWR_MIC_ALWAYS_ON = 1
};

enum BwrKeepalive {
  BWR_KEEPALIVE_OFF = 0,
  BWR_KEEPALIVE_WIFI_SCAN = 1
};

struct BwrConfig {
  char device_id[BWR_ID_LEN + 1];
  char ssid[BWR_SSID_LEN + 1];
  char password[BWR_PASS_LEN + 1];
  char wifi_country[BWR_COUNTRY_LEN + 1];
  char ntp_server[BWR_HOST_LEN + 1];
  int ntp_resync_hours;
  int record_seconds;
  int period_seconds;
  int sample_rate_hz;
  int sensor_period_seconds;
  int mic_power;
  int bme_address;  // 0 = auto, else 0x76 or 0x77
  int upload_requested;
  int input_sync_bypass;
  int sd_spi_mhz;
  int keepalive;
  int array_spacing_mm;  // millimetres, so the host test needs no floats
};

inline void bwr_copy_str(char* dst, int dst_len, const char* src) {
  if (dst_len <= 0) {
    return;
  }
  int i = 0;
  if (src) {
    for (; src[i] && i < dst_len - 1; ++i) {
      dst[i] = src[i];
    }
  }
  dst[i] = 0;
}

inline BwrConfig bwr_config_defaults(void) {
  BwrConfig c;
  memset(&c, 0, sizeof(c));
  bwr_copy_str(c.device_id, sizeof(c.device_id), "bwr01");
  bwr_copy_str(c.wifi_country, sizeof(c.wifi_country), "GB");
  bwr_copy_str(c.ntp_server, sizeof(c.ntp_server), "pool.ntp.org");
  c.ntp_resync_hours = 6;
  c.record_seconds = 60;
  c.period_seconds = 600;
  c.sample_rate_hz = 16000;
  c.sensor_period_seconds = 60;
  c.mic_power = BWR_MIC_STANDBY;
  c.bme_address = 0;
  c.upload_requested = 0;
  c.input_sync_bypass = 0;
  c.sd_spi_mhz = 25;
  c.keepalive = BWR_KEEPALIVE_OFF;
  c.array_spacing_mm = 180;
  return c;
}

inline void bwr_warn(char* warnings, int cap, const char* msg) {
  if (!warnings || cap <= 1 || !msg) {
    return;
  }
  int used = (int)strlen(warnings);
  if (used >= cap - 1) {
    return;
  }
  if (used > 0 && used < cap - 1) {
    warnings[used++] = '\n';
    warnings[used] = 0;
  }
  int i = 0;
  while (msg[i] && used < cap - 1) {
    warnings[used++] = msg[i++];
  }
  warnings[used] = 0;
}

inline void bwr_trim(char* s) {
  char* start = s;
  while (*start && isspace((unsigned char)*start)) {
    ++start;
  }
  if (start != s) {
    memmove(s, start, strlen(start) + 1);
  }
  int n = (int)strlen(s);
  while (n > 0 && isspace((unsigned char)s[n - 1])) {
    s[--n] = 0;
  }
}

inline int bwr_parse_int(const char* s, int* out) {
  if (!s || !*s) {
    return 0;
  }
  int sign = 1;
  int i = 0;
  if (s[0] == '-') {
    sign = -1;
    i = 1;
  }
  if (!s[i]) {
    return 0;
  }
  long v = 0;
  for (; s[i]; ++i) {
    if (s[i] < '0' || s[i] > '9') {
      return 0;
    }
    v = v * 10 + (s[i] - '0');
    if (v > 1000000L) {
      return 0;
    }
  }
  *out = (int)(sign * v);
  return 1;
}

inline int bwr_parse_address(const char* s, int* out) {
  if (strcmp(s, "auto") == 0) {
    *out = 0;
    return 1;
  }
  if (strcmp(s, "0x76") == 0 || strcmp(s, "0X76") == 0 || strcmp(s, "118") == 0) {
    *out = 0x76;
    return 1;
  }
  if (strcmp(s, "0x77") == 0 || strcmp(s, "0X77") == 0 || strcmp(s, "119") == 0) {
    *out = 0x77;
    return 1;
  }
  return 0;
}

inline void bwr_sanitize_id(char* id) {
  int w = 0;
  for (int i = 0; id[i] && w < BWR_ID_LEN; ++i) {
    char ch = id[i];
    if ((ch >= 'a' && ch <= 'z') || (ch >= 'A' && ch <= 'Z') ||
        (ch >= '0' && ch <= '9') || ch == '-') {
      id[w++] = ch;
    }
  }
  id[w] = 0;
  if (w == 0) {
    bwr_copy_str(id, BWR_ID_LEN + 1, "bwr01");
  }
}

inline int bwr_parse_mm(const char* s, int* mm_out) {
  // Accept "0.18" or "180" (if it contains a dot, it is metres).
  int whole = 0;
  int frac = 0;
  int frac_digits = 0;
  int i = 0;
  int saw_digit = 0;
  if (s[i] == '+') {
    ++i;
  }
  for (; s[i] && s[i] != '.'; ++i) {
    if (s[i] < '0' || s[i] > '9') {
      return 0;
    }
    saw_digit = 1;
    whole = whole * 10 + (s[i] - '0');
    if (whole > 10000) {
      return 0;
    }
  }
  if (s[i] == '.') {
    ++i;
    while (s[i]) {
      if (s[i] < '0' || s[i] > '9') {
        return 0;
      }
      if (frac_digits < 3) {
        frac = frac * 10 + (s[i] - '0');
        ++frac_digits;
      }
      ++i;
      saw_digit = 1;
    }
    while (frac_digits < 3) {
      frac *= 10;
      ++frac_digits;
    }
    if (!saw_digit) {
      return 0;
    }
    *mm_out = whole * 1000 + frac;
    return 1;
  }
  if (!saw_digit) {
    return 0;
  }
  // No decimal point: treat a small number as metres (1, 2) and a larger
  // number as millimetres (150, 180, 200).
  if (whole <= 5) {
    *mm_out = whole * 1000;
  } else {
    *mm_out = whole;
  }
  return 1;
}

inline void bwr_config_validate(BwrConfig* c, char* warnings) {
  if (c->sample_rate_hz != 16000 && c->sample_rate_hz != 32000) {
    bwr_warn(warnings, BWR_WARN_LEN, "sample_rate_hz must be 16000 or 32000; using 16000");
    c->sample_rate_hz = 16000;
  }
  if (c->record_seconds < 1 || c->record_seconds > 3600 ||
      c->period_seconds < 1 || c->period_seconds > 86400 ||
      c->record_seconds > c->period_seconds) {
    bwr_warn(warnings, BWR_WARN_LEN,
             "record_seconds/period_seconds invalid; using 60 and 600");
    c->record_seconds = 60;
    c->period_seconds = 600;
  }
  if (c->sensor_period_seconds < 1 || c->sensor_period_seconds > 3600) {
    bwr_warn(warnings, BWR_WARN_LEN, "sensor_period_seconds invalid; using 60");
    c->sensor_period_seconds = 60;
  }
  if (c->ntp_resync_hours < 1 || c->ntp_resync_hours > 168) {
    bwr_warn(warnings, BWR_WARN_LEN, "ntp_resync_hours invalid; using 6");
    c->ntp_resync_hours = 6;
  }
  if (c->sd_spi_mhz < 4 || c->sd_spi_mhz > 25) {
    bwr_warn(warnings, BWR_WARN_LEN, "sd_spi_mhz out of range; using 25");
    c->sd_spi_mhz = 25;
  }
  if (c->array_spacing_mm < 50 || c->array_spacing_mm > 1000) {
    bwr_warn(warnings, BWR_WARN_LEN, "array_spacing_m out of range; using 0.18");
    c->array_spacing_mm = 180;
  }
  if (c->wifi_country[0] &&
      !(isalpha((unsigned char)c->wifi_country[0]) &&
        isalpha((unsigned char)c->wifi_country[1]) &&
        c->wifi_country[2] == 0)) {
    bwr_warn(warnings, BWR_WARN_LEN, "wifi_country invalid; using GB");
    bwr_copy_str(c->wifi_country, sizeof(c->wifi_country), "GB");
  }
  bwr_sanitize_id(c->device_id);
}

inline void bwr_apply_key(BwrConfig* c, const char* key, const char* value, char* warnings) {
  if (strcmp(key, "device_id") == 0) {
    bwr_copy_str(c->device_id, sizeof(c->device_id), value);
    bwr_sanitize_id(c->device_id);
    return;
  }
  if (strcmp(key, "ssid") == 0) {
    if ((int)strlen(value) > BWR_SSID_LEN) {
      bwr_warn(warnings, BWR_WARN_LEN, "ssid too long; ignored");
      return;
    }
    bwr_copy_str(c->ssid, sizeof(c->ssid), value);
    return;
  }
  if (strcmp(key, "password") == 0) {
    if ((int)strlen(value) > BWR_PASS_LEN) {
      bwr_warn(warnings, BWR_WARN_LEN, "password too long; ignored");
      return;
    }
    bwr_copy_str(c->password, sizeof(c->password), value);
    return;
  }
  if (strcmp(key, "wifi_country") == 0) {
    bwr_copy_str(c->wifi_country, sizeof(c->wifi_country), value);
    return;
  }
  if (strcmp(key, "ntp_server") == 0) {
    if (value[0] == 0 || (int)strlen(value) > BWR_HOST_LEN) {
      bwr_warn(warnings, BWR_WARN_LEN, "ntp_server invalid; using pool.ntp.org");
      bwr_copy_str(c->ntp_server, sizeof(c->ntp_server), "pool.ntp.org");
      return;
    }
    bwr_copy_str(c->ntp_server, sizeof(c->ntp_server), value);
    return;
  }
  if (strcmp(key, "ntp_resync_hours") == 0) {
    int v = 0;
    if (!bwr_parse_int(value, &v)) {
      bwr_warn(warnings, BWR_WARN_LEN, "ntp_resync_hours not a number; using 6");
      c->ntp_resync_hours = 6;
    } else {
      c->ntp_resync_hours = v;
    }
    return;
  }
  if (strcmp(key, "record_seconds") == 0) {
    int v = 0;
    if (!bwr_parse_int(value, &v)) {
      bwr_warn(warnings, BWR_WARN_LEN, "record_seconds not a number; using 60");
      c->record_seconds = 60;
    } else {
      c->record_seconds = v;
    }
    return;
  }
  if (strcmp(key, "period_seconds") == 0) {
    int v = 0;
    if (!bwr_parse_int(value, &v)) {
      bwr_warn(warnings, BWR_WARN_LEN, "period_seconds not a number; using 600");
      c->period_seconds = 600;
    } else {
      c->period_seconds = v;
    }
    return;
  }
  if (strcmp(key, "sample_rate_hz") == 0) {
    int v = 0;
    if (!bwr_parse_int(value, &v)) {
      bwr_warn(warnings, BWR_WARN_LEN, "sample_rate_hz not a number; using 16000");
      c->sample_rate_hz = 16000;
    } else {
      c->sample_rate_hz = v;
    }
    return;
  }
  if (strcmp(key, "sensor_period_seconds") == 0) {
    int v = 0;
    if (!bwr_parse_int(value, &v)) {
      bwr_warn(warnings, BWR_WARN_LEN, "sensor_period_seconds not a number; using 60");
      c->sensor_period_seconds = 60;
    } else {
      c->sensor_period_seconds = v;
    }
    return;
  }
  if (strcmp(key, "mic_power") == 0) {
    if (strcmp(value, "standby") == 0) {
      c->mic_power = BWR_MIC_STANDBY;
    } else if (strcmp(value, "always_on") == 0) {
      c->mic_power = BWR_MIC_ALWAYS_ON;
    } else {
      bwr_warn(warnings, BWR_WARN_LEN, "mic_power must be standby or always_on; using standby");
      c->mic_power = BWR_MIC_STANDBY;
    }
    return;
  }
  if (strcmp(key, "bme_address") == 0) {
    int v = 0;
    if (!bwr_parse_address(value, &v)) {
      bwr_warn(warnings, BWR_WARN_LEN, "bme_address must be auto, 0x76 or 0x77; using auto");
      c->bme_address = 0;
    } else {
      c->bme_address = v;
    }
    return;
  }
  if (strcmp(key, "upload") == 0) {
    // Phase 1 ignores this. Anything other than off/0/disabled is "requested".
    if (strcmp(value, "off") == 0 || strcmp(value, "0") == 0 || strcmp(value, "disabled") == 0 ||
        value[0] == 0) {
      c->upload_requested = 0;
    } else {
      c->upload_requested = 1;
      bwr_warn(warnings, BWR_WARN_LEN, "upload is disabled in this firmware; request ignored");
    }
    return;
  }
  if (strcmp(key, "input_sync_bypass") == 0) {
    int v = 0;
    if (!bwr_parse_int(value, &v) || (v != 0 && v != 1)) {
      bwr_warn(warnings, BWR_WARN_LEN, "input_sync_bypass must be 0 or 1; using 0");
      c->input_sync_bypass = 0;
    } else {
      c->input_sync_bypass = v;
    }
    return;
  }
  if (strcmp(key, "sd_spi_mhz") == 0) {
    int v = 0;
    if (!bwr_parse_int(value, &v)) {
      bwr_warn(warnings, BWR_WARN_LEN, "sd_spi_mhz not a number; using 25");
      c->sd_spi_mhz = 25;
    } else {
      c->sd_spi_mhz = v;
    }
    return;
  }
  if (strcmp(key, "keepalive") == 0) {
    if (strcmp(value, "off") == 0 || strcmp(value, "0") == 0) {
      c->keepalive = BWR_KEEPALIVE_OFF;
    } else if (strcmp(value, "wifi_scan") == 0) {
      c->keepalive = BWR_KEEPALIVE_WIFI_SCAN;
    } else {
      bwr_warn(warnings, BWR_WARN_LEN, "keepalive must be off or wifi_scan; using off");
      c->keepalive = BWR_KEEPALIVE_OFF;
    }
    return;
  }
  if (strcmp(key, "array_spacing_m") == 0) {
    int mm = 0;
    if (!bwr_parse_mm(value, &mm)) {
      bwr_warn(warnings, BWR_WARN_LEN, "array_spacing_m invalid; using 0.18");
      c->array_spacing_mm = 180;
    } else {
      c->array_spacing_mm = mm;
    }
    return;
  }
  char buf[96];
  snprintf(buf, sizeof(buf), "ignored unknown key %s", key);
  bwr_warn(warnings, BWR_WARN_LEN, buf);
}

// Parse the whole file text. `warnings` may be null. Returns 0 on success
// (success includes "used defaults for bad values"). Never fails hard:
// unreadable lines are skipped and logged.
inline int bwr_parse_config(const char* text, BwrConfig* out, char* warnings, int warn_cap) {
  if (warnings && warn_cap > 0) {
    warnings[0] = 0;
  }
  *out = bwr_config_defaults();
  if (!text) {
    bwr_config_validate(out, warnings);
    return 0;
  }
  const char* p = text;
  while (*p) {
    char line[192];
    int n = 0;
    int too_long = 0;
    while (*p && *p != '\n' && *p != '\r') {
      if (n < (int)sizeof(line) - 1) {
        line[n++] = *p;
      } else {
        too_long = 1;
      }
      ++p;
    }
    line[n] = 0;
    if (*p == '\r') {
      ++p;
    }
    if (*p == '\n') {
      ++p;
    }
    if (too_long) {
      bwr_warn(warnings, warn_cap, "skipped a line longer than 190 characters");
      continue;
    }
    bwr_trim(line);
    if (line[0] == 0 || line[0] == '#') {
      continue;
    }
    char* eq = strchr(line, '=');
    if (!eq) {
      bwr_warn(warnings, warn_cap, "skipped a line with no '='");
      continue;
    }
    *eq = 0;
    char* key = line;
    char* value = eq + 1;
    bwr_trim(key);
    bwr_trim(value);
    if (key[0] == 0) {
      bwr_warn(warnings, warn_cap, "skipped a line with an empty key");
      continue;
    }
    bwr_apply_key(out, key, value, warnings);
  }
  bwr_config_validate(out, warnings);
  return 0;
}

// Plain-text echo for boot_log.txt. Never includes the password.
inline void bwr_config_echo(const BwrConfig* c, char* buf, int cap) {
  if (!buf || cap <= 0) {
    return;
  }
  snprintf(
      buf, (size_t)cap,
      "device_id=%s\n"
      "ssid=%s\n"
      "password=(not shown)\n"
      "wifi_country=%s\n"
      "ntp_server=%s\n"
      "ntp_resync_hours=%d\n"
      "record_seconds=%d\n"
      "period_seconds=%d\n"
      "sample_rate_hz=%d\n"
      "sensor_period_seconds=%d\n"
      "mic_power=%s\n"
      "bme_address=%s\n"
      "upload=off (disabled in this firmware)\n"
      "input_sync_bypass=%d\n"
      "sd_spi_mhz=%d\n"
      "keepalive=%s\n"
      "array_spacing_m=%d.%03d\n",
      c->device_id, c->ssid[0] ? c->ssid : "(none)", c->wifi_country, c->ntp_server,
      c->ntp_resync_hours, c->record_seconds, c->period_seconds, c->sample_rate_hz,
      c->sensor_period_seconds, c->mic_power == BWR_MIC_ALWAYS_ON ? "always_on" : "standby",
      c->bme_address == 0x76 ? "0x76" : (c->bme_address == 0x77 ? "0x77" : "auto"),
      c->input_sync_bypass, c->sd_spi_mhz,
      c->keepalive == BWR_KEEPALIVE_WIFI_SCAN ? "wifi_scan" : "off",
      c->array_spacing_mm / 1000, c->array_spacing_mm % 1000);
}
