import csv
from datetime import datetime, timezone

import numpy as np
import pytest

from bwr_server.export_animalspot import animalspot_filename, export_animalspot
from bwr_server.ingest import connect, ingest
from bwr_server.riff import read_wav, write_wav


def test_name_has_six_elements_and_refuses_underscores():
    name = animalspot_filename("unlabelled-az045-pfall", 3, 2026, "bwr01-20261201", 22200000, 22200800)
    parts = name[:-4].split("_")
    assert len(parts) == 6
    assert parts[0].startswith("unlabelled-")
    assert "-" in parts[0]
    assert parts[1] == "3"
    assert parts[2] == "2026"
    assert "_" not in parts[3]
    assert parts[3] == "bwr01-20261201"
    with pytest.raises(ValueError):
        animalspot_filename("unlabelled-az045", 1, 2026, "bwr_01-20261201", 1, 2)


def test_export_writes_ordered_mono_clips(tmp_path):
    sd = tmp_path / "sd" / "BWR" / "bwr01" / "20261201T060000Z"
    sd.mkdir(parents=True)
    tone = (np.ones((1600, 4)) * np.array([100, 200, 50, 20])).astype(np.int16)
    write_wav(sd / "clip_a.wav", tone, 16000)
    start = datetime(2026, 12, 1, 6, 10, tzinfo=timezone.utc)
    fields = [
        "file", "utc_start", "epoch_start", "time_valid", "sample_rate_hz", "channels",
        "frames_written", "expected_frames", "overruns", "max_write_latency_ms",
        "ring_high_water_bytes", "rms_ch0", "rms_ch1", "rms_ch2", "rms_ch3",
        "dc_ch0", "dc_ch1", "dc_ch2", "dc_ch3", "fw_version",
    ]
    with (sd / "clips.csv").open("w", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields)
        writer.writeheader()
        writer.writerow({
            "file": "clip_a.wav", "utc_start": "2026-12-01T06:10:00Z",
            "epoch_start": int(start.timestamp()), "time_valid": 1, "sample_rate_hz": 16000,
            "channels": 4, "frames_written": 1600, "expected_frames": 1600, "overruns": 0,
            "max_write_latency_ms": 1, "ring_high_water_bytes": 1,
            "rms_ch0": 100, "rms_ch1": 200, "rms_ch2": 50, "rms_ch3": 20,
            "dc_ch0": 100, "dc_ch1": 200, "dc_ch2": 50, "dc_ch3": 20, "fw_version": "0.1.0",
        })
    data = tmp_path / "data"
    ingest(tmp_path / "sd", data)
    conn = connect(data)
    conn.execute(
        """
        INSERT INTO events(
            device_id, run_id, clip_file, start_frame, end_frame, utc_start, utc_end,
            azimuth_deg, confidence, residual_samples, peak_ratio, snr_db, refused,
            reason, tendency_1h)
        VALUES ('bwr01', '20261201T060000Z', 'clip_a.wav', 100, 500,
                '2026-12-01T06:10:01Z', '2026-12-01T06:10:02Z',
                45, 0.8, 0.2, 8, 20, 0, NULL, -0.5)
        """
    )
    conn.execute(
        """
        INSERT INTO events(
            device_id, run_id, clip_file, start_frame, end_frame, utc_start, utc_end,
            azimuth_deg, confidence, residual_samples, peak_ratio, snr_db, refused,
            reason, tendency_1h)
        VALUES ('bwr01', '20261201T060000Z', 'clip_a.wav', 800, 1000,
                '2026-12-01T06:10:04Z', '2026-12-01T06:10:05Z',
                NULL, 0, 2, 1.1, 5, 1, 'ambiguous', 0.1)
        """
    )
    conn.commit()
    conn.close()
    out = tmp_path / "export"
    names = export_animalspot(data, out)
    assert len(names) == 2
    ids = []
    for name in names:
        parts = name[:-4].split("_")
        assert len(parts) == 6
        assert parts[0].startswith("unlabelled-")
        assert "_" not in parts[3]
        ids.append(int(parts[1]))
        wav = read_wav(out / name)
        assert wav.channels == 1
        assert wav.sample_rate == 16000
    assert ids == [1, 2]
    # Highest RMS channel is channel 1 (value 200), so the excerpt is that channel.
    first = read_wav(out / names[0])
    assert set(np.unique(first.samples).tolist()) == {200}
