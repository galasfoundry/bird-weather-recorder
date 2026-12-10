// SPDX-License-Identifier: MIT
#include "sd_store.h"

#include <Arduino.h>
#include <SPI.h>
#include <SdFat.h>

#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#include "bwr_version.h"
#include "pins.h"

namespace {
SdFat g_sd;
FsFile g_clip;

constexpr uint32_t kWavHeaderBytes = 68;

void put_u16(uint8_t* p, uint16_t v) {
  p[0] = (uint8_t)(v & 0xff);
  p[1] = (uint8_t)((v >> 8) & 0xff);
}

void put_u32(uint8_t* p, uint32_t v) {
  p[0] = (uint8_t)(v & 0xff);
  p[1] = (uint8_t)((v >> 8) & 0xff);
  p[2] = (uint8_t)((v >> 16) & 0xff);
  p[3] = (uint8_t)((v >> 24) & 0xff);
}

// WAVE_FORMAT_EXTENSIBLE, 4 channels, 16-bit PCM.
// Data size is provisional (0) until closeClip() patches it.
void build_wav_header(uint8_t* h, uint32_t sample_rate, uint32_t data_bytes) {
  memset(h, 0, kWavHeaderBytes);
  memcpy(h + 0, "RIFF", 4);
  put_u32(h + 4, 60u + data_bytes);
  memcpy(h + 8, "WAVE", 4);
  memcpy(h + 12, "fmt ", 4);
  put_u32(h + 16, 40);
  put_u16(h + 20, 0xFFFE);
  put_u16(h + 22, 4);
  put_u32(h + 24, sample_rate);
  put_u32(h + 28, sample_rate * 8u);
  put_u16(h + 32, 8);
  put_u16(h + 34, 16);
  put_u16(h + 36, 22);
  put_u16(h + 38, 16);
  put_u32(h + 40, 0);  // channel mask 0: positions are not a standard layout
  // KSDATAFORMAT_SUBTYPE_PCM
  static const uint8_t kPcmGuid[16] = {0x01, 0x00, 0x00, 0x00, 0x00, 0x00, 0x10, 0x00,
                                       0x80, 0x00, 0x00, 0xaa, 0x00, 0x38, 0x9b, 0x71};
  memcpy(h + 44, kPcmGuid, 16);
  memcpy(h + 60, "data", 4);
  put_u32(h + 64, data_bytes);
}

void format_iso(time_t t, char* buf, int cap) {
  struct tm tm_buf;
  gmtime_r(&t, &tm_buf);
  snprintf(buf, (size_t)cap, "%04d-%02d-%02dT%02d:%02d:%02dZ", tm_buf.tm_year + 1900,
           tm_buf.tm_mon + 1, tm_buf.tm_mday, tm_buf.tm_hour, tm_buf.tm_min, tm_buf.tm_sec);
}

void format_compact(time_t t, char* buf, int cap) {
  struct tm tm_buf;
  gmtime_r(&t, &tm_buf);
  snprintf(buf, (size_t)cap, "%04d%02d%02dT%02d%02d%02dZ", tm_buf.tm_year + 1900, tm_buf.tm_mon + 1,
           tm_buf.tm_mday, tm_buf.tm_hour, tm_buf.tm_min, tm_buf.tm_sec);
}
}  // namespace

bool SdStore::begin(int spi_mhz) {
  ok_ = false;
  if (spi_mhz < 4) {
    spi_mhz = 4;
  }
  if (spi_mhz > 25) {
    spi_mhz = 25;
  }
  SPI.setRX(PIN_SD_MISO);
  SPI.setTX(PIN_SD_MOSI);
  SPI.setSCK(PIN_SD_SCK);
  SPI.begin();
  SdSpiConfig cfg(PIN_SD_CS, DEDICATED_SPI, SD_SCK_MHZ(spi_mhz), &SPI);
  if (!g_sd.begin(cfg)) {
    return false;
  }
  ok_ = true;
  return true;
}

bool SdStore::readConfigText(char* buf, int cap, bool* found) {
  if (found) {
    *found = false;
  }
  if (!ok_ || !buf || cap < 2) {
    return false;
  }
  buf[0] = 0;
  FsFile f = g_sd.open("/config.txt", O_RDONLY);
  if (!f) {
    return true;
  }
  if (found) {
    *found = true;
  }
  int n = f.read(buf, (size_t)cap - 1);
  f.close();
  if (n < 0) {
    buf[0] = 0;
    return false;
  }
  buf[n] = 0;
  return true;
}

bool SdStore::startRun(const BwrConfig& cfg, bool time_valid, time_t now) {
  if (!ok_) {
    return false;
  }
  char id_dir[48];
  snprintf(id_dir, sizeof(id_dir), "/BWR/%s", cfg.device_id);
  g_sd.mkdir("/BWR");
  g_sd.mkdir(id_dir);

  char count_path[64];
  snprintf(count_path, sizeof(count_path), "%s/boot_count.txt", id_dir);
  uint32_t count = 0;
  FsFile cf = g_sd.open(count_path, O_RDONLY);
  if (cf) {
    char tmp[24];
    memset(tmp, 0, sizeof(tmp));
    int n = cf.read(tmp, sizeof(tmp) - 1);
    cf.close();
    if (n > 0) {
      count = (uint32_t)strtoul(tmp, nullptr, 10);
    }
  }
  count += 1;
  boot_index_ = count;
  cf = g_sd.open(count_path, O_RDWR | O_CREAT | O_TRUNC);
  if (cf) {
    char tmp[16];
    int n = snprintf(tmp, sizeof(tmp), "%lu\n", (unsigned long)count);
    cf.write(tmp, (size_t)n);
    cf.sync();
    cf.close();
  }

  if (time_valid) {
    char stamp[24];
    format_compact(now, stamp, sizeof(stamp));
    snprintf(run_dir_, sizeof(run_dir_), "%s/%s", id_dir, stamp);
  } else {
    snprintf(run_dir_, sizeof(run_dir_), "%s/boot%04lu", id_dir, (unsigned long)count);
  }
  if (!g_sd.mkdir(run_dir_)) {
    return false;
  }
  snprintf(boot_log_, sizeof(boot_log_), "%s/boot_log.txt", run_dir_);
  snprintf(clips_csv_, sizeof(clips_csv_), "%s/clips.csv", run_dir_);
  snprintf(sensors_csv_, sizeof(sensors_csv_), "%s/sensors.csv", run_dir_);
  return true;
}

void SdStore::logBoot(const char* line) {
  if (!ok_ || !line || boot_log_[0] == 0) {
    return;
  }
  Serial.println(line);
  FsFile f = g_sd.open(boot_log_, O_RDWR | O_CREAT | O_APPEND);
  if (!f) {
    return;
  }
  f.write(line, strlen(line));
  f.write("\n", 1);
  f.sync();
  f.close();
}

void SdStore::writeRunJson(const BwrConfig& cfg, bool time_valid) {
  if (!ok_ || run_dir_[0] == 0) {
    return;
  }
  char path[96];
  snprintf(path, sizeof(path), "%s/run.json", run_dir_);
  FsFile f = g_sd.open(path, O_RDWR | O_CREAT | O_TRUNC);
  if (!f) {
    return;
  }
  char body[640];
  int n = snprintf(
      body, sizeof(body),
      "{\n"
      "  \"device_id\": \"%s\",\n"
      "  \"fw_version\": \"%s\",\n"
      "  \"time_valid\": %d,\n"
      "  \"sample_rate_hz\": %d,\n"
      "  \"record_seconds\": %d,\n"
      "  \"period_seconds\": %d,\n"
      "  \"mic_power\": \"%s\",\n"
      "  \"array_spacing_m\": %d.%03d,\n"
      "  \"upload\": \"off\",\n"
      "  \"note\": \"Wi-Fi password is not stored here. Spacing is a note; the server array file is what direction finding uses.\"\n"
      "}\n",
      cfg.device_id, BWR_FW_VERSION, time_valid ? 1 : 0, cfg.sample_rate_hz, cfg.record_seconds,
      cfg.period_seconds, cfg.mic_power == BWR_MIC_ALWAYS_ON ? "always_on" : "standby",
      cfg.array_spacing_mm / 1000, cfg.array_spacing_mm % 1000);
  if (n > 0) {
    f.write(body, (size_t)n);
  }
  f.sync();
  f.close();
}

bool SdStore::openClip(const char* file_name, uint32_t sample_rate_hz, uint32_t expected_frames) {
  if (!ok_ || clip_open_ || !file_name) {
    return false;
  }
  snprintf(clip_path_, sizeof(clip_path_), "%s/%s", run_dir_, file_name);
  if (!g_clip.open(clip_path_, O_RDWR | O_CREAT | O_TRUNC)) {
    clip_path_[0] = 0;
    return false;
  }
  uint32_t data_bytes = expected_frames * 8u;
  // Contiguous clusters. The logical size may jump to this length on exFAT;
  // the header's data size is what the server trusts after the first sync.
  g_clip.preAllocate((uint64_t)kWavHeaderBytes + data_bytes);
  uint8_t header[kWavHeaderBytes];
  build_wav_header(header, sample_rate_hz, 0);
  if (g_clip.write(header, sizeof(header)) != sizeof(header)) {
    g_clip.close();
    write_errors_++;
    return false;
  }
  clip_open_ = true;
  clip_bytes_ = 0;
  since_sync_ = 0;
  max_latency_ms_ = 0;
  write_errors_ = 0;
  return true;
}

void SdStore::noteLatency(uint32_t dt_ms) {
  if (dt_ms > max_latency_ms_) {
    max_latency_ms_ = dt_ms;
  }
}

bool SdStore::patchClipHeader(uint32_t data_bytes) {
  uint64_t pos = g_clip.curPosition();
  uint8_t b[4];
  put_u32(b, 60u + data_bytes);
  if (!g_clip.seekSet(4) || g_clip.write(b, 4) != 4) {
    return false;
  }
  put_u32(b, data_bytes);
  if (!g_clip.seekSet(64) || g_clip.write(b, 4) != 4) {
    return false;
  }
  if (!g_clip.seekSet(pos)) {
    return false;
  }
  return true;
}

bool SdStore::writeFrames(const int16_t* interleaved, uint32_t frames) {
  if (!clip_open_ || frames == 0) {
    return clip_open_;
  }
  uint32_t bytes = frames * 8u;
  uint32_t t0 = millis();
  size_t wrote = g_clip.write(reinterpret_cast<const uint8_t*>(interleaved), bytes);
  uint32_t dt = (uint32_t)(millis() - t0);
  noteLatency(dt);
  if (wrote != bytes) {
    write_errors_++;
    return false;
  }
  clip_bytes_ += bytes;
  since_sync_ += bytes;
  if (since_sync_ >= 16384u) {
    t0 = millis();
    if (!patchClipHeader(clip_bytes_)) {
      write_errors_++;
    }
    g_clip.sync();
    noteLatency((uint32_t)(millis() - t0));
    since_sync_ = 0;
  }
  return true;
}

bool SdStore::closeClip(const ClipRow& row) {
  if (!clip_open_) {
    return false;
  }
  uint32_t t0 = millis();
  bool header_ok = patchClipHeader(clip_bytes_);
  g_clip.truncate((uint64_t)kWavHeaderBytes + clip_bytes_);
  g_clip.sync();
  g_clip.close();
  noteLatency((uint32_t)(millis() - t0));
  clip_open_ = false;
  // The final sync is often the slow one. The caller may have sampled too early.
  ClipRow stored = row;
  if (max_latency_ms_ > stored.max_write_latency_ms) {
    stored.max_write_latency_ms = max_latency_ms_;
  }

  char iso[32];
  char utc[40];
  if (row.time_valid) {
    format_iso(row.epoch_start, iso, sizeof(iso));
    snprintf(utc, sizeof(utc), "%s", iso);
  } else {
    snprintf(utc, sizeof(utc), "boot+%lums", (unsigned long)row.boot_ms);
  }
  char line[320];
  snprintf(line, sizeof(line),
           "%s,%s,%lu,%d,%lu,4,%lu,%lu,%lu,%lu,%lu,%.1f,%.1f,%.1f,%.1f,%.1f,%.1f,%.1f,%.1f,%s",
           stored.file, utc, stored.time_valid ? (unsigned long)stored.epoch_start : 0ul,
           stored.time_valid ? 1 : 0, (unsigned long)stored.sample_rate_hz,
           (unsigned long)stored.frames_written, (unsigned long)stored.expected_frames,
           (unsigned long)stored.overruns, (unsigned long)stored.max_write_latency_ms,
           (unsigned long)stored.ring_high_water_bytes, stored.rms[0], stored.rms[1], stored.rms[2],
           stored.rms[3], stored.dc[0], stored.dc[1], stored.dc[2], stored.dc[3], BWR_FW_VERSION);
  static const char* kHeader =
      "file,utc_start,epoch_start,time_valid,sample_rate_hz,channels,frames_written,"
      "expected_frames,overruns,max_write_latency_ms,ring_high_water_bytes,"
      "rms_ch0,rms_ch1,rms_ch2,rms_ch3,dc_ch0,dc_ch1,dc_ch2,dc_ch3,fw_version";
  bool csv_ok = appendLine(clips_csv_, kHeader, line);
  return header_ok && csv_ok;
}

bool SdStore::appendSensor(const SensorRow& row) {
  if (!ok_) {
    return false;
  }
  char utc[40];
  if (row.time_valid) {
    format_iso(row.epoch, utc, sizeof(utc));
  } else {
    snprintf(utc, sizeof(utc), "boot+%lums", (unsigned long)row.boot_ms);
  }
  char line[160];
  snprintf(line, sizeof(line), "%s,%lu,%d,%.2f,%.2f,%.1f,%d,%d", utc,
           row.time_valid ? (unsigned long)row.epoch : 0ul, row.time_valid ? 1 : 0, row.temp_c,
           row.pressure_hpa, row.humidity_pct, row.bme_ok ? 1 : 0, row.in_clip ? 1 : 0);
  static const char* kHeader =
      "utc,epoch_s,time_valid,temp_c,pressure_hpa,humidity_pct,bme_ok,in_clip";
  return appendLine(sensors_csv_, kHeader, line);
}

bool SdStore::appendLine(const char* path, const char* header, const char* line) {
  if (!path || path[0] == 0) {
    return false;
  }
  FsFile f = g_sd.open(path, O_RDWR | O_CREAT | O_AT_END);
  if (!f) {
    f = g_sd.open(path, O_RDWR | O_CREAT | O_APPEND);
  }
  if (!f) {
    return false;
  }
  if (f.fileSize() == 0 && header) {
    f.write(header, strlen(header));
    f.write("\n", 1);
  }
  f.write(line, strlen(line));
  f.write("\n", 1);
  f.sync();
  f.close();
  return true;
}
