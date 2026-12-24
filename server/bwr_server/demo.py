"""Build a dashboard from a synthetic recording and the recorded weather fixtures.

Nothing here calls the network. The sound is a short burst from the north-east,
delayed across a square array, so the compass has a real arrow to draw.
"""

from __future__ import annotations

import csv
import json
import math
import shutil
from datetime import datetime, timedelta, timezone
from pathlib import Path

import numpy as np

from bwr_server.analyse import analyse
from bwr_server.dashboard_build import write_dashboard
from bwr_server.doa import square_positions
from bwr_server.ingest import connect, ingest, save_weather
from bwr_server.riff import write_wav
from bwr_server.weather import parse_payload, ring_points

DEMO_START = datetime(2026, 12, 1, 6, 10, tzinfo=timezone.utc)
AZIMUTH = 40.0


def build_demo(out_dir: Path, work_dir: Path | None = None) -> Path:
    out_dir = Path(out_dir)
    work = Path(work_dir) if work_dir else out_dir / "_work"
    if work.exists():
        shutil.rmtree(work)
    sd = work / "sd" / "BWR" / "bwr01" / "20261201T060000Z"
    sd.mkdir(parents=True)
    data = work / "data"
    _write_run(sd)
    ingest(work / "sd", data)
    _attach_fixtures(data)
    array = Path(__file__).resolve().parents[1] / "array.example.yaml"
    analyse(data, array)
    write_dashboard(data, out_dir)
    return out_dir


def _write_run(sd: Path) -> None:
    fs = 16000
    n = fs * 2
    rng = np.random.default_rng(7)
    audio = rng.standard_normal((n, 4)) * 15.0
    burst = _plane(AZIMUTH, fs, int(0.6 * fs), rng)
    audio[int(0.6 * fs) : int(1.2 * fs)] += burst * 800.0
    samples = np.clip(audio, -32767, 32767).astype(np.int16)
    name = "clip_20261201T061000Z.wav"
    write_wav(sd / name, samples, fs)
    rms = np.sqrt(np.mean(samples.astype(np.float64) ** 2, axis=0))
    dc = np.mean(samples.astype(np.float64), axis=0)
    with (sd / "clips.csv").open("w", newline="", encoding="utf-8") as handle:
        fields = [
            "file", "utc_start", "epoch_start", "time_valid", "sample_rate_hz", "channels",
            "frames_written", "expected_frames", "overruns", "max_write_latency_ms",
            "ring_high_water_bytes", "rms_ch0", "rms_ch1", "rms_ch2", "rms_ch3",
            "dc_ch0", "dc_ch1", "dc_ch2", "dc_ch3", "fw_version",
        ]
        writer = csv.DictWriter(handle, fieldnames=fields)
        writer.writeheader()
        row = {
            "file": name,
            "utc_start": "2026-12-01T06:10:00Z",
            "epoch_start": int(DEMO_START.timestamp()),
            "time_valid": 1,
            "sample_rate_hz": fs,
            "channels": 4,
            "frames_written": n,
            "expected_frames": n,
            "overruns": 0,
            "max_write_latency_ms": 12,
            "ring_high_water_bytes": 4096,
            "fw_version": "0.1.0",
        }
        for index in range(4):
            row[f"rms_ch{index}"] = f"{rms[index]:.1f}"
            row[f"dc_ch{index}"] = f"{dc[index]:.1f}"
        writer.writerow(row)
        # A second clip the server must flag and then ignore for direction.
        bad = dict(row)
        bad["file"] = "clip_flagged.wav"
        bad["overruns"] = 2
        bad["utc_start"] = "2026-12-01T06:20:00Z"
        bad["epoch_start"] = int(DEMO_START.timestamp()) + 600
        for index in range(4):
            bad[f"rms_ch{index}"] = "0.0"
        writer.writerow(bad)
    write_wav(sd / "clip_flagged.wav", np.zeros((fs, 4), dtype=np.int16), fs)
    with (sd / "sensors.csv").open("w", newline="", encoding="utf-8") as handle:
        fields = ["utc", "epoch_s", "time_valid", "temp_c", "pressure_hpa", "humidity_pct", "bme_ok", "in_clip"]
        writer = csv.DictWriter(handle, fieldnames=fields)
        writer.writeheader()
        origin = datetime(2026, 12, 1, 5, 0, tzinfo=timezone.utc)
        for minute in range(0, 180):
            when = origin + timedelta(minutes=minute)
            pressure = 1016.0 - 0.4 * (minute / 60.0)
            in_clip = 1 if DEMO_START <= when < DEMO_START + timedelta(minutes=1) else 0
            writer.writerow(
                {
                    "utc": when.strftime("%Y-%m-%dT%H:%M:%SZ"),
                    "epoch_s": int(when.timestamp()),
                    "time_valid": 1,
                    "temp_c": "20.0",
                    "pressure_hpa": f"{pressure:.2f}",
                    "humidity_pct": "80.0",
                    "bme_ok": 1,
                    "in_clip": in_clip,
                }
            )
    (sd / "boot_log.txt").write_text(
        "Bird Weather Recorder 0.1.0\nSD: ok\nBME280: found at 0x76 chip_id=0x60\n"
        "NTP: ok 2026-12-01T06:00:00Z\nMICS: OK\n",
        encoding="utf-8",
    )
    (sd / "run.json").write_text(
        json.dumps({"device_id": "bwr01", "fw_version": "0.1.0", "time_valid": 1, "upload": "off"}) + "\n",
        encoding="utf-8",
    )


def _plane(azimuth_deg: float, fs: int, n: int, rng) -> np.ndarray:
    positions = square_positions(0.18)
    c = 343.2
    direction = np.array([math.sin(math.radians(azimuth_deg)), math.cos(math.radians(azimuth_deg))])
    pad = 128
    source = rng.standard_normal(n + 2 * pad)
    spec = np.fft.rfft(source)
    freqs = np.fft.rfftfreq(len(source), d=1.0 / fs)
    spec[(freqs < 1000) | (freqs > 7000)] = 0
    source = np.fft.irfft(spec, len(source))
    source /= max(np.sqrt(np.mean(source**2)), 1e-9)
    channels = []
    for mic in range(4):
        delay = -float(positions[mic] @ direction) / c * fs
        shifted = np.fft.rfft(source)
        bins = np.fft.rfftfreq(len(source))
        delayed = np.fft.irfft(shifted * np.exp(-2j * np.pi * bins * delay), len(source))
        channels.append(delayed[pad : pad + n])
    return np.stack(channels, axis=1)


def _attach_fixtures(data_dir: Path) -> None:
    fixture_dir = Path(__file__).resolve().parent / "fixtures"
    bath = json.loads((fixture_dir / "archive_bath.json").read_text(encoding="utf-8"))
    ring = json.loads((fixture_dir / "archive_ring25_3days.json").read_text(encoding="utf-8"))
    points = [(51.38, -2.36)] + [(item[2], item[3]) for item in ring_points()]
    series = parse_payload(bath, "era5_archive", [(51.38, -2.36)])
    series += parse_payload(ring, "era5_archive", points)
    conn = connect(data_dir)
    save_weather(conn, series)
    conn.commit()
    conn.close()
