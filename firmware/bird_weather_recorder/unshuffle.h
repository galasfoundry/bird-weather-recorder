// SPDX-License-Identifier: MIT
// Bit layout produced by inmp441_x2.pio.
//
// The ISR shifts left (MSB first). Sample t = 0 is the MSB and is shifted in
// first, so it lands at the top of the 32-bit word.
// DATA0 sample bit j is word bit 2j.
// DATA1 sample bit j is word bit 2j+1.
// j = 15 is the MSB. These 16 bits are the top 16 of the mic's 24-bit sample,
// so the bit pattern is already a signed 16-bit value.
#pragma once

#include <stdint.h>

inline void unshuffle_u16(uint32_t word, uint16_t* data0, uint16_t* data1) {
  uint32_t even = word & 0x55555555u;
  uint32_t odd = (word >> 1) & 0x55555555u;
  even = (even | (even >> 1)) & 0x33333333u;
  even = (even | (even >> 2)) & 0x0f0f0f0fu;
  even = (even | (even >> 4)) & 0x00ff00ffu;
  even = (even | (even >> 8)) & 0x0000ffffu;
  odd = (odd | (odd >> 1)) & 0x33333333u;
  odd = (odd | (odd >> 2)) & 0x0f0f0f0fu;
  odd = (odd | (odd >> 4)) & 0x00ff00ffu;
  odd = (odd | (odd >> 8)) & 0x0000ffffu;
  *data0 = (uint16_t)even;
  *data1 = (uint16_t)odd;
}

inline void unshuffle_s16(uint32_t word, int16_t* data0, int16_t* data1) {
  uint16_t a = 0;
  uint16_t b = 0;
  unshuffle_u16(word, &a, &b);
  *data0 = (int16_t)a;
  *data1 = (int16_t)b;
}

// Inverse of unshuffle_u16. Used by the host test and by the framing notes.
inline uint32_t shuffle_u16(uint16_t data0, uint16_t data1) {
  uint32_t word = 0;
  for (int j = 0; j < 16; ++j) {
    word |= (uint32_t)((data0 >> j) & 1u) << (2 * j);
    word |= (uint32_t)((data1 >> j) & 1u) << (2 * j + 1);
  }
  return word;
}

// Left slot (WS low): DATA0 -> ch0, DATA1 -> ch2.
// Right slot (WS high): DATA0 -> ch1, DATA1 -> ch3.
inline void frame_from_words(uint32_t left_word, uint32_t right_word, int16_t out[4]) {
  int16_t d0 = 0;
  int16_t d1 = 0;
  unshuffle_s16(left_word, &d0, &d1);
  out[0] = d0;
  out[2] = d1;
  unshuffle_s16(right_word, &d0, &d1);
  out[1] = d0;
  out[3] = d1;
}
