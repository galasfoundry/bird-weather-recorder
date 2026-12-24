# Bird weather recorder

A Raspberry Pi Pico 2 W records four microphones and a weather sensor. A program on a computer later lines those recordings up with the local pressure and with the pressure at places tens and hundreds of kilometres away. The question is whether birds pass on information about the weather. The clips are for labelling sound in context. They are not for naming the species.

Nothing here has been run on the real Pico, the microphones, or the SD card. [docs/BRINGUP.md](docs/BRINGUP.md) is the list of first tests.

## For Robin

You do not need to write code to use the recorder.

1. Download the `.uf2` file and copy it onto the Pico. The steps are in [docs/FLASHING.md](docs/FLASHING.md). Hold the white BOOTSEL button, plug in the USB cable, and drag the file onto the drive named **RP2350**.
2. Put `config.txt` on the SD card, with the Wi-Fi name and password. The Wi-Fi must be 2.4 GHz. The password sits on the card in plain text.
3. Power comes from a USB lead. Every microphone, the weather sensor, and the SD reader must be powered from the **3.3 V** pin (physical pin 36). Never use 5 V. The wire list is in [docs/WIRING.md](docs/WIRING.md).
4. After the first minute, read `boot_log.txt` on the card. `MICS: OK`, `BME280: found`, and `NTP: ok` are the lines you want.

Until a numbered release exists, the `.uf2` is the **firmware-uf2** download on the Actions page. GitHub gives you that as a zip. Open the zip and use the file ending in `.uf2`. When a release is published, the same file is attached to the release directly, with a `SHA256SUMS.txt` checksum.

### What gets written on the card

Each time you power on, a folder appears under `BWR/<device id>/`. Inside it:

- `boot_log.txt` — what happened at startup.
- `sensors.csv` — temperature, pressure, and humidity, once a minute.
- `clips.csv` — one row per recording, including whether the card kept up.
- `clip_....wav` — four channels, 16-bit, 16 kHz, one minute every ten minutes.

The light, if you fitted one on GP20, blinks slowly while waiting, stays on while recording, and blinks fast when something is wrong.

### This version does not upload

Recordings stay on the SD card. There is no network upload and no token in this project. Switching upload on later needs your explicit agreement.

### Weather data, and the licence on it

Pressure away from the recorder comes from [Open-Meteo](https://open-meteo.com/). The data is **CC BY 4.0**. Please keep the credit "Weather data by Open-Meteo.com (CC BY 4.0)".

**The free Open-Meteo service is for non-commercial use only.** If you sell the recordings, the dashboard, or anything else that depends on this weather data, you need a paid Open-Meteo plan. The historical APIs are not on the cheapest paid plan; they need the Professional plan. Nothing has to be bought to try this at home.

Citation: Zippenfenig, P. (2023). Open-Meteo.com Weather API. https://doi.org/10.5281/zenodo.7970649

### A few things worth knowing before it goes outside

- The microphones and the Pico are not waterproof. Microphone ports need foam, and the weather sensor has to breathe but stay dry.
- A microphone outside can record people talking. Point it at a private garden or woodland, not at a path or a neighbour's garden.
- 16 kHz only keeps sound up to 8 kHz, and the microphones are already quiet by then. Many bird sounds are higher. `sample_rate_hz=32000` is allowed and uses about twice the card space. Listen to the first recordings before changing it.
- Some USB power banks switch off when the recorder is idle. See [docs/BRINGUP.md](docs/BRINGUP.md) test T7.

## On a computer

Python 3.11 or newer, and numpy.

```
python -m pip install -e "./server[dev]"
python -m bwr_server ingest --sd /path/to/sd-copy --data ./data
python -m bwr_server weather --data ./data --start 2026-12-01 --end 2026-12-03
python -m bwr_server analyse --data ./data --array server/array.example.yaml
python -m bwr_server export --format animalspot --data ./data --out ./export
python -m bwr_server dashboard --data ./data --out ./site
python -m bwr_server demo --out dashboard/demo
```

`demo` needs no network and no SD card. It writes a sample dashboard you can open in a browser. The direction arrow in that sample is a synthetic clap from 40 degrees, not a real bird.

`export` writes mono clips named the way ANIMAL-SPOT expects (`CLASS-label_id_year_tape_startMs_endMs.wav`). Set ANIMAL-SPOT's sample rate to 16000 so it does not resample. No code from ANIMAL-SPOT is included here; that project is GPL.

The server estimates direction with GCC-PHAT on the six microphone pairs. It reports a compass bearing and refuses when the peaks disagree or a tone could fit several delays. It does not report up versus down. The array size lives in `server/array.example.yaml`, not in the Pico program.

## What is in the repository

| Folder | What it is |
|---|---|
| `firmware/` | Arduino program for the Pico 2 W. One PIO block clocks all four microphones and reads both data wires. |
| `server/` | Python: read the card, fetch weather, estimate direction, export clips, build the dashboard. |
| `dashboard/vendor/` | uPlot, so the dashboard works with no internet connection. |
| `docs/` | Flashing, wiring, and the hardware tests. |

The firmware is Arduino C++ on the Earle Philhower core **6.5.0**, board `rp2040:rp2040:rpipico2w`, 150 MHz, Wi-Fi region UK. CI builds the `.uf2`. The committed `inmp441_x2.pio.h` is generated by that core's pioasm, and CI fails if it drifts.

```
firmware/tests/host/run_tests.sh
pytest server/tests
```

## Licence

MIT. See [LICENSE](LICENSE) and [THIRD_PARTY.md](THIRD_PARTY.md). The Arduino core is LGPL-2.1, so the `.uf2` is distributed with this source available.
