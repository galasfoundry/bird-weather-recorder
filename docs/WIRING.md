# Wiring (provisional)

This map is the one approved to start from. It has not been tried on the real boards. If the built hardware does not match this page, stop and ask before changing the program.

Power for the microphones, the BME280, and the microSD reader comes from **3V3(OUT), physical pin 36**. Do not use 5 V. Do not use VBUS. The Pico pins are damaged by 5 V, and the INMP441 must stay between 1.62 V and 3.63 V.

The 3V3 pin should stay under 300 mA. Four INMP441 microphones are about 2.2 mA each. The SD card uses more while it writes. That total is meant to stay under 300 mA. Do not hang other gadgets on this pin.

## Pins

Physical pin numbers are the standard Pico 40-pin layout. GPIO is the name used in the program.

| What | GPIO | Physical pin | Notes |
|---|---|---|---|
| Mic clock SCK | GP10 | 14 | Shared by all four mics |
| Mic word select WS | GP11 | 15 | Must be the next pin after SCK |
| Mic data, pair A | GP12 | 16 | Mics 0 and 1. 100 kΩ resistor from this wire to GND |
| Mic data, pair B | GP13 | 17 | Mics 2 and 3. Must be the next pin after data A. 100 kΩ to GND |
| SD card data out (MISO) | GP16 | 21 | |
| SD card select (CS) | GP17 | 22 | |
| SD card clock (SCK) | GP18 | 24 | |
| SD card data in (MOSI) | GP19 | 25 | |
| Weather sensor data (SDA) | GP4 | 6 | BME280 |
| Weather sensor clock (SCL) | GP5 | 7 | BME280 |
| Status light | GP20 | 26 | Optional. Pin, then a 330 Ω resistor, then the light, then GND |
| 3.3 V power | 3V3(OUT) | 36 | Mics, BME280, SD reader |
| Ground | GND | 3, 8, 13, 18, 23, 28, 33, 38 | |

Do not use GP23, GP24, GP25, or GP29. Those belong to the Wi-Fi chip. The tiny light already on the Pico is on the Wi-Fi chip and goes out when Wi-Fi is turned off, so the status light has to be a separate one on GP20.

## Microphones

All four share one clock (GP10) and one word-select (GP11). They do not have separate clocks.

| Mic | Channel in the file | L/R pin | Data wire | Place on the square |
|---|---|---|---|---|
| 0 | ch0 | GND (left) | GP12 | North-west |
| 1 | ch1 | 3.3 V (right) | GP12 | North-east |
| 2 | ch2 | GND (left) | GP13 | South-east |
| 3 | ch3 | 3.3 V (right) | GP13 | South-west |

North is the array's +y direction. East is +x. Looking down on the square:

```
        North
   mic 0      mic 1
   (NW)        (NE)

   mic 3      mic 2
   (SW)        (SE)
        South
```

Each microphone also needs:

- VDD to 3.3 V, with a 0.1 µF capacitor from VDD to GND close to the microphone.
- GND to GND.
- SCK to GP10.
- WS to GP11.
- CHIPEN high. Most breakout boards already tie this high.

The side of the square is not fixed in the program. A starting size is 18 cm. The server file `server/array.example.yaml` is where that number is set for direction finding. Change it to the size you actually build.

## Parts on hand

- 4 QiYT INMP441 breakouts.
- Pi Hut BME280.
- Pi Hut 3.3 V microSD breakout.
- 32 GB card.

The SD breakout must be a 3.3 V part. This Pi Hut one is. Do not substitute a 5 V reader.

The BME280 board's address pin decides 0x76 or 0x77. `bme_address=auto` in `config.txt` tries both. A chip id of 0x60 in `boot_log.txt` is a real BME280. 0x58 is a BMP280 (no humidity) sold as the wrong part.

## Bring-up tests

Nothing in this repository has been run on the real hardware. These tests are the first things to do with the boards. Fuller steps are in [BRINGUP.md](BRINGUP.md).

| Test | What you do | What "good" looks like |
|---|---|---|
| T1 | Play a steady 1 kHz tone near one microphone | That channel is a clean sine of about 1 kHz, not noise or a mangled wave |
| T2 | Only if T1 fails | Set `input_sync_bypass=1` in `config.txt` and try T1 again |
| T3 | Tap each microphone in turn | Only the matching channel jumps |
| T4 | Clap at the centre, the same distance from all four | The four channels peak within one sample of each other |
| T5 | Clap from the north, east, south, and west, at least 3 m away | The reported direction is close to the real one. Write down the error. Do not assume a number |
| T6 | Leave it recording for an hour (60 s every 10 min) | `overruns` is 0 in `clips.csv`. Write down `max_write_latency_ms` |
| T7 | Run 24 hours on the power bank you will actually use | It stays on. Many banks switch off a light load |
| T8 | Compare the BME280 with the weather service for the same hour | Chip id 0x60, and the pressure trend agrees once the heights match. Keep the sensor out of the Pico's heat |

Clips with `overruns` greater than 0 are ignored for direction finding. A silent channel usually means a data wire or an L/R pin is wrong.
