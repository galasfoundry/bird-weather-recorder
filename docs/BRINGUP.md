# First tests on the real hardware

Nothing in this project has been run on a Pico, a microphone, or an SD card. These tests are the way to find out if the timing, the wires, and the card are right. They do not block the software review. They do block trusting any recording.

Read [WIRING.md](WIRING.md) for the pin map and [FLASHING.md](FLASHING.md) for getting the program on and the card set up. Power everything from 3V3(OUT), pin 36. Never 5 V.

After each test, copy the new folder under `BWR/` off the card and read `boot_log.txt` and `clips.csv`. You can open a `.wav` in Audacity. You should see four wiggling lines, not four flat lines.

## T1. Is the sound a real tone?

Play a steady 1 kHz tone from a phone, close to one microphone, during a recording.

Open that channel. You want a smooth wave that repeats about a thousand times a second.

If it looks like hiss, or like a tone that is the right pitch but badly distorted, the program may be sampling one bit early or late, or on the wrong clock edge. The microphone datasheet never states the edge. The program assumes the usual I2S rule (data changes on the falling edge, we sample on the rising edge). That assumption is unproven on this board.

## T2. Only if T1 failed

In `config.txt` set:

```
input_sync_bypass=1
```

Power-cycle and repeat T1.

The chip adds "two cycles" of delay on its inputs and does not say whether those cycles are the fast system clock or the slower microphone clock. If they are the slow clock, the bits are sampled late and T1 fails. This switch tells the chip to skip that delay on the two data pins. Leave it at 0 if T1 already looks right.

## T3. Is each microphone on the right channel?

Tap or speak at each microphone in turn, with the others covered.

| Where you tap | Channel that should jump |
|---|---|
| North-west, L/R tied to GND, data on GP12 | ch0 |
| North-east, L/R tied to 3.3 V, data on GP12 | ch1 |
| South-east, L/R tied to GND, data on GP13 | ch2 |
| South-west, L/R tied to 3.3 V, data on GP13 | ch3 |

If a different channel jumps, the L/R pin or the data wire is swapped. `boot_log.txt` saying `ch2 silent` usually means that microphone's data wire or L/R tie.

## T4. Do the four channels share one clock?

Clap on the crossing of the two diagonals, so the clap is the same distance from all four microphones.

The spike should land on the same sample in all four channels, within one sample. A fixed offset that never changes means a wiring or left/right mistake, not a real delay.

## T5. Does the direction make sense?

Clap from the north, the east, the south, and the west, at least 3 metres away, in a fairly open spot.

On a computer, with the server installed:

```
python -m bwr_server ingest --sd /path/to/the/card/copy --data ./data
python -m bwr_server analyse --data ./data --array server/array.example.yaml
```

Set `spacing_m` in the array file to the size you actually built before you trust the number.

Write down the reported direction and the real direction. That error is the accuracy. This project does not promise a number. Tones and whistles are often refused on purpose, because several delays fit the same note. A refused row is the program saying it does not know, which is better than a confident wrong arrow.

Only the compass direction is meaningful. The four microphones are flat, so "up" and "down" cannot be told apart.

## T6. Can the SD card keep up?

Leave the recorder running for one hour at the normal schedule (60 seconds of sound every 10 minutes) on the card you will use in the field.

In `clips.csv`, `overruns` must be 0 on every row. Write the largest `max_write_latency_ms` into this file once you have it. The program keeps about two seconds of sound in memory because SD cards sometimes pause for a long time while they erase. That pause has never been measured on this card.

A clip with any overrun is ignored for direction finding.

## T7. Does the power bank stay on?

Run for 24 hours on the power bank you will actually use.

Many banks switch off when the current is low. The Pico and four microphones are a small load, especially between recordings, when the microphones and the Wi-Fi are off. If the bank shuts down, use one with an always-on or low-current mode.

`keepalive=wifi_scan` in `config.txt` can pulse the Wi-Fi radio while the recorder is idle, which draws more current. It is off by default and it has not been tried. Do not turn it on as a first guess.

## T8. Is the weather sensor the right chip?

`boot_log.txt` should say `chip_id=0x60`. `0x58` is a BMP280, which has no humidity sensor.

Compare the pressure trend with Open-Meteo for the same hour. Absolute pressure can disagree by a hectopascal or two, and the sensor should be reduced to sea level before comparing with `pressure_msl`. The trend matters more than the absolute number.

Mount the sensor away from the Pico. The board warms itself. The sensor also has to be able to breathe, and it must stay dry. The microphones and the Pico are not waterproof. Outdoor use needs a box with foam over the microphone ports. That box is not part of this software.

## What to write down

- T1: clean sine, or not.
- T2: whether the bypass switch was needed.
- T5: degrees off, for each compass point.
- T6: the biggest `max_write_latency_ms`, and that overruns were 0.
- T7: whether the power bank stayed on.
- T8: chip id, and whether the pressure trend matched.
