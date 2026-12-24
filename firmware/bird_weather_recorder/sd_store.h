// SPDX-License-Identifier: MIT
#pragma once

#include <stdint.h>
#include <time.h>

#include "config_parse.h"

struct SensorRow {
  bool time_valid;
  time_t epoch;
  uint32_t boot_ms;
  float temp_c;
  float pressure_hpa;
  float humidity_pct;
  bool bme_ok;
  bool in_clip;
};

struct ClipRow {
  char file[64];
  bool time_valid;
  time_t epoch_start;
  uint32_t boot_ms;
  uint32_t sample_rate_hz;
  uint32_t frames_written;
  uint32_t expected_frames;
  uint32_t overruns;
  uint32_t max_write_latency_ms;
  uint32_t ring_high_water_bytes;
  float rms[4];
  float dc[4];
};

// SdFat on SPI0. The main loop is the only code that calls these methods.
class SdStore {
 public:
  bool begin(int spi_mhz);
  bool ok() const { return ok_; }
  // Reads /config.txt. *found is false when the file is missing (defaults apply).
  bool readConfigText(char* buf, int cap, bool* found);
  bool startRun(const BwrConfig& cfg, bool time_valid, time_t now);
  void logBoot(const char* line);
  void writeRunJson(const BwrConfig& cfg, bool time_valid);
  uint32_t bootIndex() const { return boot_index_; }
  const char* runDir() const { return run_dir_; }

  bool openClip(const char* file_name, uint32_t sample_rate_hz, uint32_t expected_frames);
  bool writeFrames(const int16_t* interleaved, uint32_t frames);
  bool closeClip(const ClipRow& row);
  bool clipOpen() const { return clip_open_; }
  uint32_t maxWriteLatencyMs() const { return max_latency_ms_; }
  uint32_t writeErrors() const { return write_errors_; }

  bool appendSensor(const SensorRow& row);

 private:
  bool ok_ = false;
  bool clip_open_ = false;
  uint32_t boot_index_ = 0;
  uint32_t max_latency_ms_ = 0;
  uint32_t write_errors_ = 0;
  uint32_t clip_bytes_ = 0;
  uint32_t since_sync_ = 0;
  char run_dir_[80] = {0};
  char clip_path_[128] = {0};
  char clips_csv_[96] = {0};
  char sensors_csv_[96] = {0};
  char boot_log_[96] = {0};

  bool patchClipHeader(uint32_t data_bytes);
  bool appendLine(const char* path, const char* header, const char* line);
  void noteLatency(uint32_t dt_ms);
};
