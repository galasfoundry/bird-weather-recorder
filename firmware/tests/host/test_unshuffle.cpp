// SPDX-License-Identifier: MIT
// Host test for the PIO word layout and the clock divider.
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>

#include "timing.h"
#include "unshuffle.h"

static int g_fails = 0;

static void expect_true(bool cond, const char* msg) {
  if (!cond) {
    fprintf(stderr, "FAIL %s\n", msg);
    g_fails++;
  }
}

static void expect_u16(uint16_t got, uint16_t want, const char* msg) {
  if (got != want) {
    fprintf(stderr, "FAIL %s got 0x%04x want 0x%04x\n", msg, got, want);
    g_fails++;
  }
}

static void expect_s16(int16_t got, int16_t want, const char* msg) {
  if (got != want) {
    fprintf(stderr, "FAIL %s got %d want %d\n", msg, got, want);
    g_fails++;
  }
}

static uint32_t lcg(uint32_t* state) {
  *state = (*state * 1664525u) + 1013904223u;
  return *state;
}

int main() {
  uint16_t d0 = 0;
  uint16_t d1 = 0;
  unshuffle_u16(0x55555555u, &d0, &d1);
  expect_u16(d0, 0xFFFF, "even bits are DATA0");
  expect_u16(d1, 0x0000, "odd bits clear");
  unshuffle_u16(0xAAAAAAAAu, &d0, &d1);
  expect_u16(d0, 0x0000, "even bits clear");
  expect_u16(d1, 0xFFFF, "odd bits are DATA1");

  // data0 bit 15 -> word bit 30. data1 bit 0 -> word bit 1.
  unshuffle_u16((1u << 30) | (1u << 1), &d0, &d1);
  expect_u16(d0, 0x8000, "DATA0 sign bit");
  expect_u16(d1, 0x0001, "DATA1 LSB");

  const uint16_t ends[4] = {0x0000, 0x7FFF, 0x8000, 0xFFFF};
  for (int i = 0; i < 4; ++i) {
    for (int j = 0; j < 4; ++j) {
      uint32_t word = shuffle_u16(ends[i], ends[j]);
      unshuffle_u16(word, &d0, &d1);
      expect_u16(d0, ends[i], "endpoint data0");
      expect_u16(d1, ends[j], "endpoint data1");
      int16_t s0 = 0;
      int16_t s1 = 0;
      unshuffle_s16(word, &s0, &s1);
      expect_s16(s0, (int16_t)ends[i], "signed data0");
      expect_s16(s1, (int16_t)ends[j], "signed data1");
    }
  }

  uint32_t state = 1;
  for (int n = 0; n < 400; ++n) {
    uint16_t a = (uint16_t)(lcg(&state) & 0xFFFF);
    uint16_t b = (uint16_t)(lcg(&state) & 0xFFFF);
    uint32_t word = shuffle_u16(a, b);
    unshuffle_u16(word, &d0, &d1);
    expect_u16(d0, a, "random data0");
    expect_u16(d1, b, "random data1");
  }

  int16_t frame[4] = {0, 0, 0, 0};
  uint32_t left = shuffle_u16(0x1111, 0x2222);
  uint32_t right = shuffle_u16(0x3333, 0x4444);
  frame_from_words(left, right, frame);
  expect_s16(frame[0], 0x1111, "ch0 left DATA0");
  expect_s16(frame[1], 0x3333, "ch1 right DATA0");
  expect_s16(frame[2], 0x2222, "ch2 left DATA1");
  expect_s16(frame[3], 0x4444, "ch3 right DATA1");

  ClockDiv div;
  expect_true(clock_div_for(150000000u, 16000u, &div), "16 kHz divider");
  expect_true(div.ipart == 48 && div.fpart == 212, "16 kHz is 48 + 212/256");
  expect_true(clock_div_for(150000000u, 32000u, &div), "32 kHz divider");
  expect_true(div.ipart == 24 && div.fpart == 106, "32 kHz is 24 + 106/256");
  expect_true(!clock_div_for(150000000u, 44100u, &div), "44100 rejected");
  expect_true(pio_clock_hz(16000u) == 3072000u, "PIO clock 3.072 MHz");

  if (g_fails) {
    fprintf(stderr, "%d failures\n", g_fails);
    return 1;
  }
  printf("unshuffle and timing ok\n");
  return 0;
}
