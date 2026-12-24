import csv
from datetime import datetime, timezone
from pathlib import Path

import numpy as np

from bwr_server.ingest import connect, ingest
from bwr_server.riff import write_wav


def _run(root: Path) -> None:
    run = root / "BWR" / "bwr01" / "20261201T060000Z"
    run.mkdir(parents=True)
    rng = np.random.default_rng(0)
    loud = (rng.standard_normal((800, 4)) * 400).astype(np.int16)
    write_wav(run / "clip_ok.wav", loud, 16000)
    write_wav(run / "clip_bad.wav", np.zeros((400, 4), dtype=np.int16), 16000)
    start = datetime(2026, 12, 1, 6, 10, tzinfo=timezone.utc)
    fields = [
        "file", "utc_start", "epoch_start", "time_valid", "sample_rate_hz", "channels",
        "frames_written", "expected_frames", "overruns", "max_write_latency_ms",
        "ring_high_water_bytes", "rms_ch0", "rms_ch1", "rms_ch2", "rms_ch3",
        "dc_ch0", "dc_ch1", "dc_ch2", "dc_ch3", "fw_version",
    ]
    with (run / "clips.csv").open("w", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields)
        writer.writeheader()
        writer.writerow({
            "file": "clip_ok.wav", "utc_start": "2026-12-01T06:10:00Z",
            "epoch_start": int(start.timestamp()), "time_valid": 1, "sample_rate_hz": 16000,
            "channels": 4, "frames_written": 800, "expected_frames": 800, "overruns": 0,
            "max_write_latency_ms": 5, "ring_high_water_bytes": 1000,
            "rms_ch0": 400, "rms_ch1": 400, "rms_ch2": 400, "rms_ch3": 400,
            "dc_ch0": 0, "dc_ch1": 0, "dc_ch2": 0, "dc_ch3": 0, "fw_version": "0.1.0",
        })
        writer.writerow({
            "file": "clip_bad.wav", "utc_start": "boot+1000ms", "epoch_start": 0,
            "time_valid": 0, "sample_rate_hz": 16000, "channels": 4, "frames_written": 400,
            "expected_frames": 400, "overruns": 3, "max_write_latency_ms": 800,
            "ring_high_water_bytes": 200000,
            "rms_ch0": 0, "rms_ch1": 0, "rms_ch2": 0, "rms_ch3": 0,
            "dc_ch0": 0, "dc_ch1": 0, "dc_ch2": 0, "dc_ch3": 0, "fw_version": "0.1.0",
        })
    with (run / "sensors.csv").open("w", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=[
            "utc", "epoch_s", "time_valid", "temp_c", "pressure_hpa", "humidity_pct", "bme_ok", "in_clip",
        ])
        writer.writeheader()
        writer.writerow({
            "utc": "2026-12-01T06:10:00Z", "epoch_s": int(start.timestamp()), "time_valid": 1,
            "temp_c": 11.5, "pressure_hpa": 1012.2, "humidity_pct": 80, "bme_ok": 1, "in_clip": 1,
        })


def _dump(data: Path):
    conn = connect(data)
    clips = conn.execute(
        "SELECT file, flagged, flag_reason, frames_written FROM clips ORDER BY file"
    ).fetchall()
    sensors = conn.execute("SELECT utc, pressure_hpa FROM sensor_rows ORDER BY utc").fetchall()
    conn.close()
    return [(row["file"], row["flagged"], row["flag_reason"], row["frames_written"]) for row in clips], [
        (row["utc"], row["pressure_hpa"]) for row in sensors
    ]


def test_ingest_is_idempotent_and_flags_bad_clips(tmp_path):
    sd = tmp_path / "sd"
    data = tmp_path / "data"
    _run(sd)
    first = ingest(sd, data)
    snapshot = _dump(data)
    second = ingest(sd, data)
    assert _dump(data) == snapshot
    assert first == second
    flags = dict((name, (flagged, reason)) for name, flagged, reason, _frames in snapshot[0])
    assert flags["clip_ok.wav"][0] == 0
    assert flags["clip_bad.wav"][0] == 1
    assert "overruns" in flags["clip_bad.wav"][1]
    assert "time_invalid" in flags["clip_bad.wav"][1]
    assert "silent" in flags["clip_bad.wav"][1]
