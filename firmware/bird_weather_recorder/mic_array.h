// SPDX-License-Identifier: MIT
#pragma once

#include <stdint.h>

// One PIO state machine clocks SCK and WS and reads DATA0 and DATA1.
// DMA ping-pongs into a 256 KiB SRAM ring (2.05 s at 16 kHz).
// The main loop is the only caller of read(); the ISR only rearms DMA.
class MicArray {
 public:
  bool begin(uint32_t sample_rate_hz, bool input_sync_bypass);
  void start();
  void stop();
  bool running() const { return running_; }
  // Copy up to max_frames interleaved int16 frames (ch0, ch1, ch2, ch3).
  uint32_t read(int16_t* interleaved, uint32_t max_frames);
  // Drop anything already in the ring so the next read is "now".
  void syncConsumer();
  void markClipStart();
  uint32_t clipOverruns() const;
  uint32_t highWaterBytes() const;
  uint32_t sampleRate() const { return sample_rate_hz_; }

 private:
  bool running_ = false;
  bool began_ = false;
  uint32_t sample_rate_hz_ = 16000;
  uint32_t clip_overrun_base_ = 0;
};
