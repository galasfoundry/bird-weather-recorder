#!/usr/bin/env python3
"""Cycle-level check of inmp441_x2 against an idealised INMP441.

This proves the framing in the committed PIO header: which edge is sampled,
which bits are kept, and how the two data pins are packed. It does not prove
real silicon. Bring-up tests T1 and T2 do that.

The mic model follows the I2S convention the firmware assumes: WS changes on
a falling SCK edge, and the MSB is driven on the next falling edge (one SCK
after the WS change). The PIO samples on the rising edge.
"""

from __future__ import annotations

import random
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
HEADER = ROOT / "bird_weather_recorder" / "inmp441_x2.pio.h"


def load_program(path: Path) -> list[tuple[int, int, int, int]]:
    text = path.read_text()
    words = [int(x, 16) for x in re.findall(r"0x([0-9a-f]{4}),", text)]
    if len(words) != 20:
        raise SystemExit(f"expected 20 instructions, found {len(words)}")
    program = []
    for word in words:
        op = word >> 13
        side = (word >> 11) & 0x3
        delay = (word >> 8) & 0x7
        arg = word & 0xFF
        program.append((op, side, delay, arg))
    return program


def unshuffle(word: int) -> tuple[int, int]:
    data0 = 0
    data1 = 0
    for bit in range(16):
        data0 |= ((word >> (2 * bit)) & 1) << bit
        data1 |= ((word >> (2 * bit + 1)) & 1) << bit
    return data0, data1


def run(program: list[tuple[int, int, int, int]], frames: list[dict[str, int]]) -> list[int]:
    """Return FIFO words. Each mic value is a 24-bit integer."""
    pc = 0
    x = 0
    y = 0
    isr = 0
    count = 0
    pushed: list[int] = []
    prev_sck = 1
    prev_ws = 1
    sd = [None, None]
    frame_idx = -1
    bitpos = None
    slot = None

    def on_falling(ws_now: int) -> None:
        nonlocal frame_idx, bitpos, slot, prev_ws, sd
        if ws_now != prev_ws:
            slot = ws_now
            bitpos = -1
            if ws_now == 0:
                frame_idx += 1
            sd = [None, None]
        else:
            bitpos = -1 if bitpos is None else bitpos + 1
        prev_ws = ws_now
        if bitpos is not None and 0 <= bitpos < 24 and 0 <= frame_idx < len(frames):
            sample = frames[frame_idx]
            left = slot == 0
            ch0 = sample["A_L" if left else "A_R"]
            ch1 = sample["B_L" if left else "B_R"]
            sd = [(ch0 >> (23 - bitpos)) & 1, (ch1 >> (23 - bitpos)) & 1]
        else:
            sd = [None, None]

    cycles = 0
    limit = 64 * 3 * (len(frames) + 2) + 50
    while len(pushed) < 2 * len(frames) and cycles < limit:
        cycles += 1
        op, side, delay, arg = program[pc]
        new_sck = side & 1
        new_ws = (side >> 1) & 1
        if prev_sck == 1 and new_sck == 0:
            on_falling(new_ws)
        prev_sck = new_sck
        npc = pc + 1
        if op == 7:  # set
            dest = (arg >> 5) & 7
            val = arg & 31
            if dest == 1:
                x = val
            elif dest == 2:
                y = val
        elif op == 2:  # in
            bits = [(sd[0] if sd[0] is not None else 0), (sd[1] if sd[1] is not None else 0)]
            val = (bits[1] << 1) | bits[0]
            isr = ((isr << 2) | val) & 0xFFFFFFFF
            count += 2
            if count >= 32:
                pushed.append(isr)
                isr = 0
                count = 0
        elif op == 0:  # jmp
            cond = (arg >> 5) & 7
            target = arg & 31
            if cond == 2:  # x--
                if x != 0:
                    npc = target
                x = (x - 1) & 0xFFFFFFFF
            elif cond == 4:  # y--
                if y != 0:
                    npc = target
                y = (y - 1) & 0xFFFFFFFF
            else:
                raise SystemExit(f"unexpected jmp condition {cond}")
        elif op == 5:
            pass  # nop (mov y, y)
        else:
            raise SystemExit(f"unexpected opcode {op}")
        cycles += delay
        pc = 0 if npc > 19 else npc
    if len(pushed) < 2 * len(frames):
        raise SystemExit(f"only pushed {len(pushed)} words in {cycles} cycles")
    return pushed


def main() -> int:
    program = load_program(HEADER)
    random.seed(1)
    frames = [{key: random.getrandbits(24) for key in ("A_L", "A_R", "B_L", "B_R")} for _ in range(6)]
    pushed = run(program, frames)
    for index, frame in enumerate(frames):
        data0_l, data1_l = unshuffle(pushed[2 * index])
        data0_r, data1_r = unshuffle(pushed[2 * index + 1])
        got = [data0_l, data1_l, data0_r, data1_r]
        exp = [frame[key] >> 8 for key in ("A_L", "B_L", "A_R", "B_R")]
        if got != exp:
            print("mismatch", index, [hex(v) for v in got], [hex(v) for v in exp])
            return 1
    print(f"pio framing sim ok ({len(frames)} frames)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
