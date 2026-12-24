// SPDX-License-Identifier: MIT
#include "scheduler.h"

#include <Arduino.h>

#include <math.h>
#include <stdio.h>
#include <string.h>

#include "bwr_version.h"
#include "clock_sync.h"
#include "config_parse.h"
#include "env_sensor.h"
#include "mic_array.h"
#include "sd_store.h"
#include "status_led.h"
#include "upload_stub.h"

namespace {
StatusLed g_led;
SdStore g_store;
EnvSensor g_env;
ClockSync g_clock;
MicArray g_mics;
BwrConfig g_cfg;

bool g_sd_ok = false;
bool g_mics_ok = false;
bool g_recording = false;
bool g_mics_left_running = false;

uint32_t g_discard_left = 0;
uint32_t g_frames_written = 0;
uint32_t g_frames_target = 0;
time_t g_clip_epoch = 0;
uint32_t g_clip_ms = 0;
bool g_clip_time_valid = false;
char g_clip_file[64];
double g_sum[4];
double g_sumsq[4];

time_t g_next_clip_epoch = 0;
uint32_t g_next_clip_ms = 0;
bool g_use_epoch_schedule = false;

uint32_t g_last_sensor_ms = 0;
time_t g_last_sensor_bucket = -1;
time_t g_last_ntp_epoch = 0;
uint32_t g_last_ntp_attempt_ms = 0;
uint32_t g_last_keepalive_ms = 0;

int16_t g_pcm[256 * 4];

void logLine(const char* line) {
  g_store.logBoot(line);
}

void planNextClip(bool after_boot) {
  g_use_epoch_schedule = g_clock.timeValid();
  if (!g_use_epoch_schedule) {
    uint32_t wait_ms = after_boot ? 5000u : (uint32_t)g_cfg.period_seconds * 1000u;
    g_next_clip_ms = millis() + wait_ms;
    g_next_clip_epoch = 0;
    return;
  }
  time_t now = time(nullptr);
  time_t period = (time_t)g_cfg.period_seconds;
  time_t boundary = (now / period) * period;
  if (after_boot && (now - boundary) <= 2) {
    g_next_clip_epoch = now;
  } else {
    g_next_clip_epoch = boundary + period;
    if (g_next_clip_epoch <= now) {
      g_next_clip_epoch += period;
    }
  }
}

bool clipDue() {
  if (g_use_epoch_schedule && g_clock.timeValid()) {
    return time(nullptr) >= g_next_clip_epoch;
  }
  return (int32_t)(millis() - g_next_clip_ms) >= 0;
}

int secondsUntilClip() {
  if (g_use_epoch_schedule && g_clock.timeValid()) {
    time_t now = time(nullptr);
    if (g_next_clip_epoch <= now) {
      return 0;
    }
    return (int)(g_next_clip_epoch - now);
  }
  int32_t delta = (int32_t)(g_next_clip_ms - millis());
  if (delta < 0) {
    return 0;
  }
  return (int)(delta / 1000);
}

void takeSensor(bool in_clip) {
  SensorRow row;
  memset(&row, 0, sizeof(row));
  row.time_valid = g_clock.timeValid();
  row.epoch = row.time_valid ? time(nullptr) : 0;
  row.boot_ms = millis();
  row.in_clip = in_clip;
  float t = 0, p = 0, h = 0;
  row.bme_ok = g_env.ok() && g_env.read(&t, &p, &h);
  row.temp_c = t;
  row.pressure_hpa = p;
  row.humidity_pct = h;
  g_store.appendSensor(row);
  g_last_sensor_ms = millis();
  if (row.time_valid) {
    g_last_sensor_bucket = row.epoch / g_cfg.sensor_period_seconds;
  }
}

void maybeSensor(bool in_clip) {
  if (!g_sd_ok) {
    return;
  }
  bool due = false;
  if (g_clock.timeValid()) {
    time_t now = time(nullptr);
    time_t bucket = now / g_cfg.sensor_period_seconds;
    if (bucket != g_last_sensor_bucket && (now % g_cfg.sensor_period_seconds) < 5) {
      due = true;
    }
  } else if ((uint32_t)(millis() - g_last_sensor_ms) >= (uint32_t)g_cfg.sensor_period_seconds * 1000u) {
    due = true;
  }
  if (due) {
    takeSensor(in_clip);
  }
}

bool ntpDue() {
  if (g_cfg.ssid[0] == 0) {
    return false;
  }
  if (g_clock.timeValid()) {
    time_t age = time(nullptr) - g_last_ntp_epoch;
    return age >= (time_t)g_cfg.ntp_resync_hours * 3600;
  }
  return (uint32_t)(millis() - g_last_ntp_attempt_ms) > 600000u;
}

void doNtp() {
  g_last_ntp_attempt_ms = millis();
  bool ok = g_clock.sync(g_cfg.ssid, g_cfg.password, g_cfg.ntp_server, 15000);
  if (ok) {
    g_last_ntp_epoch = time(nullptr);
    g_use_epoch_schedule = true;
    planNextClip(false);
  }
  logLine(g_clock.status());
}

void finishClip() {
  ClipRow row;
  memset(&row, 0, sizeof(row));
  snprintf(row.file, sizeof(row.file), "%s", g_clip_file);
  row.time_valid = g_clip_time_valid;
  row.epoch_start = g_clip_epoch;
  row.boot_ms = g_clip_ms;
  row.sample_rate_hz = (uint32_t)g_cfg.sample_rate_hz;
  row.frames_written = g_frames_written;
  row.expected_frames = g_frames_target;
  row.overruns = g_mics.clipOverruns() + g_store.writeErrors();
  row.max_write_latency_ms = g_store.maxWriteLatencyMs();
  row.ring_high_water_bytes = g_mics.highWaterBytes();
  for (int c = 0; c < 4; ++c) {
    if (g_frames_written == 0) {
      row.rms[c] = 0;
      row.dc[c] = 0;
    } else {
      row.dc[c] = (float)(g_sum[c] / (double)g_frames_written);
      row.rms[c] = (float)sqrt(g_sumsq[c] / (double)g_frames_written);
    }
  }
  g_store.closeClip(row);
  if (g_cfg.mic_power == BWR_MIC_STANDBY) {
    g_mics.stop();
    g_mics_left_running = false;
  } else {
    g_mics.syncConsumer();
    g_mics_left_running = true;
  }
  g_recording = false;
  g_led.setMode(LED_IDLE);
  planNextClip(false);
  char done[96];
  snprintf(done, sizeof(done), "CLIP: %s frames=%lu overruns=%lu", row.file,
           (unsigned long)row.frames_written, (unsigned long)row.overruns);
  logLine(done);
}

void startClip() {
  if (!g_mics_ok) {
    planNextClip(false);
    return;
  }
  g_clip_time_valid = g_clock.timeValid();
  g_clip_epoch = g_clip_time_valid ? time(nullptr) : 0;
  g_clip_ms = millis();
  if (g_clip_time_valid) {
    struct tm tm_buf;
    gmtime_r(&g_clip_epoch, &tm_buf);
    snprintf(g_clip_file, sizeof(g_clip_file), "clip_%04d%02d%02dT%02d%02d%02dZ.wav",
             tm_buf.tm_year + 1900, tm_buf.tm_mon + 1, tm_buf.tm_mday, tm_buf.tm_hour,
             tm_buf.tm_min, tm_buf.tm_sec);
  } else {
    snprintf(g_clip_file, sizeof(g_clip_file), "clip_t%09lums.wav", (unsigned long)g_clip_ms);
  }
  g_frames_target = (uint32_t)g_cfg.record_seconds * (uint32_t)g_cfg.sample_rate_hz;
  if (!g_store.openClip(g_clip_file, (uint32_t)g_cfg.sample_rate_hz, g_frames_target)) {
    g_led.setMode(LED_ERROR);
    logLine("CLIP: could not open the wav file");
    planNextClip(false);
    return;
  }
  memset(g_sum, 0, sizeof(g_sum));
  memset(g_sumsq, 0, sizeof(g_sumsq));
  g_frames_written = 0;
  if (!g_mics.running()) {
    g_mics.start();
    g_discard_left = (uint32_t)g_cfg.sample_rate_hz * 3u / 10u;
  } else {
    g_mics.syncConsumer();
    g_discard_left = 0;
  }
  g_mics.markClipStart();
  g_recording = true;
  g_led.setMode(LED_RECORD);
  char line[96];
  snprintf(line, sizeof(line), "CLIP: start %s", g_clip_file);
  logLine(line);
}

void consumeFrames(uint32_t n) {
  uint32_t i = 0;
  while (i < n && g_discard_left > 0) {
    g_discard_left--;
    i++;
  }
  if (i >= n || g_frames_written >= g_frames_target) {
    return;
  }
  uint32_t frames = n - i;
  if (g_frames_written + frames > g_frames_target) {
    frames = g_frames_target - g_frames_written;
  }
  if (frames == 0) {
    return;
  }
  g_store.writeFrames(g_pcm + (i * 4), frames);
  for (uint32_t k = 0; k < frames; ++k) {
    const int16_t* s = g_pcm + ((i + k) * 4);
    for (int c = 0; c < 4; ++c) {
      double v = (double)s[c];
      g_sum[c] += v;
      g_sumsq[c] += v * v;
    }
  }
  g_frames_written += frames;
}

void serviceRecording() {
  uint32_t n = g_mics.read(g_pcm, 256);
  if (n > 0) {
    consumeFrames(n);
  }
  if (g_frames_written >= g_frames_target) {
    finishClip();
  }
}

void runSelfTest() {
  if (!g_mics.begin((uint32_t)g_cfg.sample_rate_hz, g_cfg.input_sync_bypass != 0)) {
    logLine("MICS: CHECK WIRING (capture did not start)");
    g_led.setMode(LED_ERROR);
    g_mics_ok = false;
    return;
  }
  g_mics_ok = true;
  g_mics.start();
  uint32_t discard = (uint32_t)g_cfg.sample_rate_hz * 3u / 10u;
  uint32_t need = (uint32_t)g_cfg.sample_rate_hz;
  uint32_t dropped = 0;
  uint32_t got = 0;
  double sum[4] = {0, 0, 0, 0};
  double sumsq[4] = {0, 0, 0, 0};
  uint32_t t0 = millis();
  while (got < need && (uint32_t)(millis() - t0) < 4000u) {
    uint32_t n = g_mics.read(g_pcm, 256);
    for (uint32_t i = 0; i < n && got < need; ++i) {
      if (dropped < discard) {
        dropped++;
        continue;
      }
      for (int c = 0; c < 4; ++c) {
        double v = (double)g_pcm[i * 4 + c];
        sum[c] += v;
        sumsq[c] += v * v;
      }
      got++;
    }
    g_led.tick();
  }
  int silent[4];
  int nsilent = 0;
  for (int c = 0; c < 4; ++c) {
    float rms = 0;
    float dc = 0;
    if (got > 0) {
      dc = (float)(sum[c] / (double)got);
      rms = (float)sqrt(sumsq[c] / (double)got);
    }
    char line[64];
    snprintf(line, sizeof(line), "mic ch%d rms=%.1f dc=%.1f", c, rms, dc);
    logLine(line);
    // Starting guess only. A dead channel sits near zero. Real rooms are louder.
    if (got == 0 || rms < 8.0f) {
      silent[nsilent++] = c;
    }
  }
  if (got < need / 2 || nsilent > 0) {
    char line[96];
    if (got < need / 2) {
      snprintf(line, sizeof(line), "MICS: CHECK WIRING (only %lu samples)", (unsigned long)got);
    } else {
      int used = snprintf(line, sizeof(line), "MICS: CHECK WIRING (");
      for (int i = 0; i < nsilent && used < (int)sizeof(line) - 12; ++i) {
        used += snprintf(line + used, sizeof(line) - (size_t)used, "%sch%d silent", i ? ", " : "",
                         silent[i]);
      }
      snprintf(line + used, sizeof(line) - (size_t)used, ")");
    }
    logLine(line);
    g_led.setMode(LED_ERROR);
  } else {
    logLine("MICS: OK");
  }
  if (g_cfg.mic_power == BWR_MIC_STANDBY) {
    g_mics.stop();
    g_mics_left_running = false;
  } else {
    g_mics.syncConsumer();
    g_mics.markClipStart();
    g_mics_left_running = true;
  }
}
}  // namespace

void bwr_setup() {
  g_led.begin();
  g_led.setMode(LED_IDLE);
  Serial.begin(115200);
  delay(50);
  Serial.println("bird-weather-recorder " BWR_FW_VERSION);

  g_cfg = bwr_config_defaults();
  // SD clock is unknown until config is read. Start at 25 MHz, the default.
  g_sd_ok = g_store.begin(25);
  if (!g_sd_ok) {
    g_led.setMode(LED_ERROR);
    Serial.println("SD: not found. Check wiring and the card.");
    return;
  }

  static char text[2048];
  bool found = false;
  static char warnings[BWR_WARN_LEN];
  warnings[0] = 0;
  if (!g_store.readConfigText(text, sizeof(text), &found) || !found) {
    g_cfg = bwr_config_defaults();
  } else {
    bwr_parse_config(text, &g_cfg, warnings, BWR_WARN_LEN);
  }

  // Re-open at the configured SPI speed if it is not the default we just used.
  if (g_cfg.sd_spi_mhz != 25) {
    g_sd_ok = g_store.begin(g_cfg.sd_spi_mhz);
    if (!g_sd_ok) {
      g_led.setMode(LED_ERROR);
      Serial.println("SD: failed at the configured speed");
      return;
    }
  }

  g_env.begin(g_cfg.bme_address);

  bool ntp_ok = false;
  if (g_cfg.ssid[0]) {
    ntp_ok = g_clock.sync(g_cfg.ssid, g_cfg.password, g_cfg.ntp_server, 20000);
    if (ntp_ok) {
      g_last_ntp_epoch = time(nullptr);
    }
  } else {
    g_clock.sync("", "", g_cfg.ntp_server, 0);
  }
  g_last_ntp_attempt_ms = millis();

  time_t now = g_clock.timeValid() ? time(nullptr) : 0;
  if (!g_store.startRun(g_cfg, g_clock.timeValid(), now)) {
    g_led.setMode(LED_ERROR);
    Serial.println("SD: could not create the run folder");
    g_sd_ok = false;
    return;
  }

  char line[192];
  snprintf(line, sizeof(line), "Bird Weather Recorder %s", BWR_FW_VERSION);
  logLine(line);
  snprintf(line, sizeof(line), "Build: %s %s", __DATE__, __TIME__);
  logLine(line);
  logLine("SD: ok");
  if (!found) {
    logLine("Config: missing /config.txt, using defaults");
  } else {
    logLine("Config: loaded");
  }
  static char echo[700];
  bwr_config_echo(&g_cfg, echo, sizeof(echo));
  // echo contains several lines. Write them one by one.
  char* cursor = echo;
  while (cursor && *cursor) {
    char* nl = strchr(cursor, '\n');
    if (nl) {
      *nl = 0;
    }
    if (cursor[0]) {
      logLine(cursor);
    }
    if (!nl) {
      break;
    }
    cursor = nl + 1;
  }
  if (warnings[0]) {
    cursor = warnings;
    while (cursor && *cursor) {
      char* nl = strchr(cursor, '\n');
      if (nl) {
        *nl = 0;
      }
      if (cursor[0]) {
        char wline[200];
        snprintf(wline, sizeof(wline), "Config warning: %s", cursor);
        logLine(wline);
      }
      if (!nl) {
        break;
      }
      cursor = nl + 1;
    }
  }
  logLine("Wi-Fi region in this build: UK. wifi_country in config.txt is recorded only.");
  logLine("Upload: off (disabled in this firmware)");
  if (!upload_enabled()) {
    upload_pending_files();
  }

  if (g_env.ok()) {
    snprintf(line, sizeof(line), "BME280: found at 0x%02X chip_id=0x%02X", g_env.address(),
             g_env.chipId());
  } else if (g_env.chipId() == 0x58) {
    snprintf(line, sizeof(line), "BME280: chip 0x58 at 0x%02X is a BMP280, not a BME280",
             g_env.address());
  } else if (g_env.chipId() != 0) {
    snprintf(line, sizeof(line), "BME280: unexpected chip 0x%02X at 0x%02X", g_env.chipId(),
             g_env.address());
  } else {
    snprintf(line, sizeof(line), "BME280: not found");
  }
  logLine(line);

  if (g_clock.timeValid()) {
    struct tm tm_buf;
    time_t synced = time(nullptr);
    gmtime_r(&synced, &tm_buf);
    snprintf(line, sizeof(line), "NTP: ok %04d-%02d-%02dT%02d:%02d:%02dZ", tm_buf.tm_year + 1900,
             tm_buf.tm_mon + 1, tm_buf.tm_mday, tm_buf.tm_hour, tm_buf.tm_min, tm_buf.tm_sec);
  } else {
    snprintf(line, sizeof(line), "%s", g_clock.status());
  }
  logLine(line);

  runSelfTest();
  g_store.writeRunJson(g_cfg, g_clock.timeValid());
  takeSensor(false);
  planNextClip(true);
  if (g_clock.timeValid()) {
    struct tm tm_buf;
    gmtime_r(&g_next_clip_epoch, &tm_buf);
    snprintf(line, sizeof(line), "Next clip: %04d-%02d-%02dT%02d:%02d:%02dZ", tm_buf.tm_year + 1900,
             tm_buf.tm_mon + 1, tm_buf.tm_mday, tm_buf.tm_hour, tm_buf.tm_min, tm_buf.tm_sec);
  } else {
    snprintf(line, sizeof(line), "Next clip: about 5 seconds after boot (clock not set)");
  }
  logLine(line);
  (void)ntp_ok;
}

void bwr_loop() {
  g_led.tick();
  if (!g_sd_ok) {
    return;
  }
  if (g_recording) {
    serviceRecording();
    maybeSensor(true);
    return;
  }
  maybeSensor(false);
  if (ntpDue() && secondsUntilClip() >= 45) {
    doNtp();
  }
  if (g_cfg.keepalive == BWR_KEEPALIVE_WIFI_SCAN && secondsUntilClip() >= 40 &&
      (uint32_t)(millis() - g_last_keepalive_ms) >= 25000u) {
    g_clock.keepalivePulse();
    g_last_keepalive_ms = millis();
  }
  if (g_mics_ok && clipDue()) {
    startClip();
  }
}
