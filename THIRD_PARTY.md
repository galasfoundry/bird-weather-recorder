# Third-party notices

This project's own code is under the MIT licence (see `LICENSE`). The pieces below are someone else's work. We link some of them, vendor one of them, and only follow a file-name pattern for another.

| Piece | Licence | How it is used |
|---|---|---|
| [earlephilhower/arduino-pico](https://github.com/earlephilhower/arduino-pico) 6.5.0, including its I2S library as a reference for side-set clocks | LGPL-2.1 | The firmware is built on this core. The distributed `.uf2` is linked with it. Source for this project is this repository. The PIO program here is original; the core's single-pin I2S program was read as a pattern and was not copied. |
| [SdFat](https://github.com/greiman/SdFat) 2.3.1 by Bill Greiman (bundled with the core) | MIT | Linked. SD card files. |
| [Adafruit BME280 Library](https://github.com/adafruit/Adafruit_BME280_Library) 2.3.0 | BSD-style (see the library's `LICENSE`) | Linked. The library reads the sensor. |
| [Adafruit BusIO](https://github.com/adafruit/Adafruit_BusIO) 1.17.4 | MIT | Linked. Required by the BME280 library. |
| [Adafruit Unified Sensor](https://github.com/adafruit/Adafruit_Unified_Sensor) 1.1.15 | BSD-style / MIT (see the library) | Linked. Required by the BME280 library. |
| [uPlot](https://github.com/leeoniya/uPlot) 1.6.32 by Leon Sorokin | MIT | Vendored in `dashboard/vendor/`. The licence text is `dashboard/vendor/uPlot.LICENSE`. |
| [ANIMAL-SPOT](https://github.com/ChristianBergler/ANIMAL-SPOT) | GPL-3.0 | Format only. The exporter writes filenames in the shape the tool expects. No code from that repository is in this one. |
| Open-Meteo weather data | CC BY 4.0 | Not code. Attribution is required. The free API is non-commercial only. See the README. |
| [meta1203/pico-inmp441](https://github.com/meta1203/pico-inmp441) | Apache-2.0 | Consulted as prior art for a one-microphone PIO recorder. No code was copied. |
| Raspberry Pi Pico SDK and examples | BSD-3-Clause | Used through the Arduino core. No example source was copied. |

Weather citation: Zippenfenig, P. (2023). Open-Meteo.com Weather API. https://doi.org/10.5281/zenodo.7970649
