// SPDX-License-Identifier: MIT
// Capture path. Not run on real silicon yet. See docs/BRINGUP.md tests T1-T4.
//
// The PIO program samples on the rising SCK edge (I2S convention). The RP2350
// input synchroniser adds "two cycles" of latency and the datasheet does not
// name the clock. If T1 looks like a shifted or distorted tone, set
// input_sync_bypass=1 in config.txt and try again (test T2).

#include "mic_array.h"

#include <Arduino.h>

#include "hardware/clocks.h"
#include "hardware/dma.h"
#include "hardware/gpio.h"
#include "hardware/irq.h"
#include "hardware/pio.h"
#include "hardware/sync.h"

#include "inmp441_x2.pio.h"
#include "pins.h"
#include "timing.h"
#include "unshuffle.h"

namespace {
constexpr uint32_t kRingWords = 65536;  // 256 KiB
constexpr uint32_t kHalfWords = kRingWords / 2;
constexpr uint32_t kRingMask = kRingWords - 1;

uint32_t g_ring[kRingWords];
int g_dma[2] = {-1, -1};
PIO g_pio = nullptr;
uint g_sm = 0;
uint g_offset = 0;
pio_sm_config g_sm_cfg;
bool g_have_cfg = false;

volatile uint32_t g_completed_words = 0;
volatile uint32_t g_consumed_words = 0;
volatile uint32_t g_overruns = 0;
volatile uint32_t g_high_water_words = 0;

void note_high_water(uint32_t produced, uint32_t consumed) {
  if (produced >= consumed) {
    uint32_t gap = produced - consumed;
    if (gap > g_high_water_words) {
      g_high_water_words = gap;
    }
  }
}

void on_half_done(int index) {
  g_completed_words += kHalfWords;
  uint32_t consumed = g_consumed_words;
  if (g_completed_words - consumed > kRingWords) {
    g_overruns++;
  }
  note_high_water(g_completed_words, consumed);
  dma_channel_set_write_addr(g_dma[index], g_ring + (index * kHalfWords), false);
  dma_channel_set_trans_count(g_dma[index], kHalfWords, false);
}

void dma_isr() {
  for (int i = 0; i < 2; ++i) {
    if (g_dma[i] < 0) {
      continue;
    }
    if (!dma_channel_get_irq0_status(g_dma[i])) {
      continue;
    }
    dma_channel_acknowledge_irq0(g_dma[i]);
    on_half_done(i);
  }
}

uint32_t produced_snapshot() {
  uint32_t irq = save_and_disable_interrupts();
  uint32_t completed = g_completed_words;
  int active = -1;
  if (g_dma[0] >= 0 && dma_channel_is_busy(g_dma[0])) {
    active = 0;
  } else if (g_dma[1] >= 0 && dma_channel_is_busy(g_dma[1])) {
    active = 1;
  }
  uint32_t extra = 0;
  if (active >= 0) {
    uint32_t base = (uint32_t)(g_ring + active * kHalfWords);
    uint32_t addr = dma_channel_hw_addr(g_dma[active])->write_addr;
    if (addr >= base) {
      extra = (addr - base) / sizeof(uint32_t);
      if (extra > kHalfWords) {
        extra = kHalfWords;
      }
    }
  }
  restore_interrupts(irq);
  return completed + extra;
}

void arm_channel(int index) {
  dma_channel_config cfg = dma_channel_get_default_config(g_dma[index]);
  channel_config_set_transfer_data_size(&cfg, DMA_SIZE_32);
  channel_config_set_read_increment(&cfg, false);
  channel_config_set_write_increment(&cfg, true);
  channel_config_set_dreq(&cfg, pio_get_dreq(g_pio, g_sm, false));
  channel_config_set_chain_to(&cfg, g_dma[index ^ 1]);
  dma_channel_configure(g_dma[index], &cfg, g_ring + (index * kHalfWords), &g_pio->rxf[g_sm],
                        kHalfWords, false);
  dma_channel_set_irq0_enabled(g_dma[index], true);
}
}  // namespace

bool MicArray::begin(uint32_t sample_rate_hz, bool input_sync_bypass) {
  if (began_) {
    return true;
  }
  uint32_t sys_hz = clock_get_hz(clk_sys);
  ClockDiv div;
  if (!clock_div_for(sys_hz, sample_rate_hz, &div)) {
    return false;
  }
  sample_rate_hz_ = sample_rate_hz;

  PIO candidates[2] = {pio0, pio1};
  bool claimed = false;
  for (int i = 0; i < 2 && !claimed; ++i) {
    PIO pio = candidates[i];
    if (!pio_can_add_program(pio, &inmp441_x2_program)) {
      continue;
    }
    int sm = pio_claim_unused_sm(pio, false);
    if (sm < 0) {
      continue;
    }
    g_pio = pio;
    g_sm = (uint)sm;
    g_offset = pio_add_program(pio, &inmp441_x2_program);
    claimed = true;
  }
  if (!claimed) {
    return false;
  }

  g_dma[0] = dma_claim_unused_channel(false);
  g_dma[1] = dma_claim_unused_channel(false);
  if (g_dma[0] < 0 || g_dma[1] < 0) {
    return false;
  }

  for (int pin = PIN_MIC_SCK; pin <= PIN_MIC_DATA1; ++pin) {
    pio_gpio_init(g_pio, (uint)pin);
  }
  gpio_set_pulls(PIN_MIC_DATA0, false, true);
  gpio_set_pulls(PIN_MIC_DATA1, false, true);
  uint32_t data_mask = (1u << PIN_MIC_DATA0) | (1u << PIN_MIC_DATA1);
  pio_set_input_sync_bypass_with_mask(g_pio, input_sync_bypass ? data_mask : 0, data_mask);

  g_sm_cfg = inmp441_x2_program_get_default_config(g_offset);
  sm_config_set_sideset_pins(&g_sm_cfg, PIN_MIC_SCK);
  sm_config_set_in_pins(&g_sm_cfg, PIN_MIC_DATA0);
  sm_config_set_in_shift(&g_sm_cfg, false, true, 32);
  sm_config_set_fifo_join(&g_sm_cfg, PIO_FIFO_JOIN_RX);
  sm_config_set_clkdiv_int_frac(&g_sm_cfg, div.ipart, div.fpart);
  g_have_cfg = true;

  irq_set_exclusive_handler(DMA_IRQ_0, dma_isr);
  irq_set_enabled(DMA_IRQ_0, true);
  began_ = true;
  return true;
}

void MicArray::start() {
  if (!began_ || !g_have_cfg) {
    return;
  }
  if (running_) {
    return;
  }
  pio_sm_set_enabled(g_pio, g_sm, false);
  pio_sm_init(g_pio, g_sm, g_offset, &g_sm_cfg);
  pio_sm_set_consecutive_pindirs(g_pio, g_sm, PIN_MIC_SCK, 2, true);
  pio_sm_set_consecutive_pindirs(g_pio, g_sm, PIN_MIC_DATA0, 2, false);
  pio_sm_clear_fifos(g_pio, g_sm);

  g_completed_words = 0;
  g_consumed_words = 0;
  g_overruns = 0;
  g_high_water_words = 0;
  clip_overrun_base_ = 0;

  arm_channel(0);
  arm_channel(1);
  dma_channel_acknowledge_irq0(g_dma[0]);
  dma_channel_acknowledge_irq0(g_dma[1]);
  // DMA waits on the PIO RX DREQ, so it is armed before the clocks start.
  dma_channel_start(g_dma[0]);
  pio_sm_set_enabled(g_pio, g_sm, true);
  running_ = true;
}

void MicArray::stop() {
  if (!running_) {
    return;
  }
  pio_sm_set_enabled(g_pio, g_sm, false);
  dma_channel_abort(g_dma[0]);
  dma_channel_abort(g_dma[1]);
  pio_sm_clear_fifos(g_pio, g_sm);
  running_ = false;
}

uint32_t MicArray::read(int16_t* interleaved, uint32_t max_frames) {
  if (!interleaved || max_frames == 0 || !running_) {
    return 0;
  }
  uint32_t produced = produced_snapshot();
  uint32_t consumed = g_consumed_words;
  if (produced < consumed) {
    return 0;
  }
  uint32_t avail = produced - consumed;
  // Stay a few words behind the live DMA write.
  if (avail <= 8) {
    return 0;
  }
  avail -= 8;
  avail &= ~1u;
  uint32_t frames = avail / 2u;
  if (frames > max_frames) {
    frames = max_frames;
  }
  for (uint32_t i = 0; i < frames; ++i) {
    uint32_t i0 = consumed & kRingMask;
    uint32_t i1 = (consumed + 1u) & kRingMask;
    frame_from_words(g_ring[i0], g_ring[i1], interleaved + (i * 4u));
    consumed += 2u;
  }
  g_consumed_words = consumed;
  note_high_water(produced, consumed);
  if (produced - consumed > kRingWords) {
    g_overruns++;
  }
  return frames;
}

void MicArray::syncConsumer() {
  uint32_t produced = produced_snapshot();
  g_consumed_words = produced & ~1u;
}

void MicArray::markClipStart() {
  clip_overrun_base_ = g_overruns;
  g_high_water_words = 0;
}

uint32_t MicArray::clipOverruns() const {
  uint32_t total = g_overruns;
  if (total < clip_overrun_base_) {
    return total;
  }
  return total - clip_overrun_base_;
}

uint32_t MicArray::highWaterBytes() const {
  return g_high_water_words * (uint32_t)sizeof(uint32_t);
}
