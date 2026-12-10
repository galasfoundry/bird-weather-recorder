# Put the program on the Pico

This is for Robin. You do not need to install Arduino, Python, or a terminal.

You are copying one file onto the board. The board looks like a USB stick for a moment, then it restarts itself.

## What you need

- The Raspberry Pi Pico 2 W.
- A micro-USB cable that carries data. A charge-only lead will not work. If the computer does not see the board, try another cable.
- The microSD card.
- Your Windows 10 laptop.

## 1. Download the program

The program is a file whose name ends in `.uf2`.

**Best place:** the Releases page.

https://github.com/galasfoundry/bird-weather-recorder/releases

Open the latest release. Download the file ending in `.uf2`. You can also download `SHA256SUMS.txt` if you want to check the file later. You can skip that check.

**If there is no release yet:** use the Actions page.

https://github.com/galasfoundry/bird-weather-recorder/actions

1. Open the newest run with a green tick.
2. Scroll to Artifacts.
3. Download **firmware-uf2**. That download is a zip file.
4. Open the zip. Inside it, find the file ending in `.uf2`.

Optional check, one line. You can skip this. It only tells you the download was not damaged. In the Windows search box type `cmd` and press Enter. Then paste this, with the path changed to where you saved the file:

```
certutil -hashfile bird_weather_recorder.ino.uf2 SHA256
```

The long number should match the line for that file in `SHA256SUMS.txt`.

## 2. Copy the program onto the board

1. Unplug the Pico.
2. Find the small white **BOOTSEL** button. It is on the end of the board, near the USB socket.

```
        USB socket
    +-----------------+
    |   [ BOOTSEL ]   |   <- white button, hold this
    |                 |
    |    Pico 2 W     |
    |                 |
    +-----------------+
```

3. Hold the button down.
4. While still holding it, plug the USB cable into the laptop.
5. Wait about one second, then let go.
6. A drive named **RP2350** appears in File Explorer. (This board is a Pico 2, so the name is RP2350, not RPI-RP2.)
7. Drag the `.uf2` file onto that drive.
8. The drive disappears on its own. That is success, not an error. The board has restarted into the new program.

This replaces whatever was on the board before, including MicroPython. You do not uninstall anything first.

## 3. If the drive does not appear

- Try another cable. Many cables only charge.
- Try another USB port.
- Unplug, hold BOOTSEL, and plug in again. The button has to be down at the moment you plug in.
- Wait a few seconds. Windows can be slow to show a new drive.

The board cannot be wrecked by a bad program. See "If you need to start again" below.

## 4. Prepare the SD card

The card can be FAT32 or exFAT. A new 32 GB card is usually already formatted. If your laptop can open the card, you do not need to format it.

1. Copy `firmware/config.example.txt` from this project onto the card.
2. Rename that copy to `config.txt`.
3. It must sit in the top of the card, not inside a folder.
4. Open `config.txt` in Notepad.
5. Put your Wi-Fi name after `ssid=`.
6. Put your Wi-Fi password after `password=`.

The Wi-Fi must be **2.4 GHz**. This Pico cannot use a 5 GHz-only network. A phone hotspot needs 2.4 GHz turned on.

The password is stored as ordinary text on the card. Anyone who has the card can read it. Do not use a password you also use for banking or email. A guest network is a good choice.

Leave `upload=off`. This version cannot upload recordings anywhere.

## 5. First switch-on

1. Unplug the Pico from the laptop.
2. Put the SD card in the recorder.
3. Power the Pico from the USB cable (laptop or a power bank).
4. Wait about one minute. The first start talks to the clock on the internet, then listens to the microphones for a second.
5. Unplug the power.
6. Put the SD card back in the laptop.
7. Open the folder `BWR`, then the device name (usually `bwr01`), then the newest folder.
8. Open `boot_log.txt` in Notepad.

Lines to look for:

- `SD: ok` means the card worked.
- `BME280: found` means the weather sensor answered. `chip_id=0x60` is the right chip. `0x58` means the board is a different sensor and humidity will not work.
- `NTP: ok` and a time ending in `Z` means the clock was set. If it says the Wi-Fi did not connect, check the name, the password, and that the network is 2.4 GHz.
- `MICS: OK` means all four microphones made some sound. `MICS: CHECK WIRING` names a channel that was silent. Channel numbers are in the wiring page.

The recorder will not start a real recording at a random moment. With a good clock it waits for the next 10-minute mark (for example 06:10, 06:20). `boot_log.txt` says when the next one is due. Leave it running past that time, then look for a `clip_....wav` file.

## 6. The light

If you fitted the small light on GP20:

- Slow blink: waiting.
- Steady on: recording.
- Fast blink: something is wrong (no SD card, or the microphone test failed). Read `boot_log.txt`.

## 7. Wires

The wire list is in [WIRING.md](WIRING.md). It is provisional. It can change if the parts turn out to be wired differently.

Power every microphone, the weather sensor, and the SD card reader from **3V3(OUT)**, physical pin 36. Never use 5 V. The Pico pins are not safe at 5 V, and the microphones are not either.

## 8. Power bank

Some power banks switch off when a device uses very little current. The Pico plus four microphones is a small load, so a bank may shut down after a short time and the recorder will stop.

If that happens, use a bank with a "low current" or "always on" mode. There is a line `keepalive=off` in `config.txt`. Leave it off unless someone who has read the bring-up notes changes it. It is not a fix to try at random.

## 9. A later update

Repeat section 2 with the new `.uf2`. Your recordings stay on the SD card. The program on the board is the only thing that is replaced.

## 10. If you need to start again

The board cannot be bricked by software. BOOTSEL lives in read-only memory.

To wipe the flash, download `flash_nuke.uf2` from the Raspberry Pi pico-examples page:

https://www.raspberrypi.com/documentation/microcontrollers/pico-series.html

Hold BOOTSEL, plug in, and drag `flash_nuke.uf2` onto the RP2350 drive, the same way as the recorder program. Then drag the recorder `.uf2` on again.

## What this program does not do

It does not upload recordings. Turning that on later needs your explicit agreement, and a write token must never be stored in this project.
