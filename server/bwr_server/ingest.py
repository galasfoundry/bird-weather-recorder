"""Copy an SD card folder into a data directory and an SQLite database.

Running ingest again on the same folder rewrites the same rows. Clips with
overruns, an unset clock, or a silent channel are flagged and are not used
for direction finding.
"""

from __future__ import annotations

import csv
import json
import sqlite3
from pathlib import Path

import numpy as np

from bwr_server.riff import read_wav, write_wav

SILENT_RMS = 8.0

SCHEMA = """
CREATE TABLE IF NOT EXISTS devices (
    device_id TEXT PRIMARY KEY
);
CREATE TABLE IF NOT EXISTS runs (
    device_id TEXT NOT NULL,
    run_id TEXT NOT NULL,
    time_valid INTEGER NOT NULL,
    fw_version TEXT,
    boot_log TEXT,
    PRIMARY KEY (device_id, run_id)
);
CREATE TABLE IF NOT EXISTS clips (
    device_id TEXT NOT NULL,
    run_id TEXT NOT NULL,
    file TEXT NOT NULL,
    utc_start TEXT,
    epoch_start INTEGER,
    time_valid INTEGER NOT NULL,
    sample_rate_hz INTEGER,
    channels INTEGER,
    frames_written INTEGER,
    expected_frames INTEGER,
    overruns INTEGER,
    max_write_latency_ms INTEGER,
    ring_high_water_bytes INTEGER,
    rms_ch0 REAL, rms_ch1 REAL, rms_ch2 REAL, rms_ch3 REAL,
    dc_ch0 REAL, dc_ch1 REAL, dc_ch2 REAL, dc_ch3 REAL,
    fw_version TEXT,
    flagged INTEGER NOT NULL,
    flag_reason TEXT,
    ch4_relpath TEXT,
    mix_relpath TEXT,
    PRIMARY KEY (device_id, run_id, file)
);
CREATE TABLE IF NOT EXISTS sensor_rows (
    device_id TEXT NOT NULL,
    run_id TEXT NOT NULL,
    utc TEXT NOT NULL,
    epoch_s INTEGER,
    time_valid INTEGER NOT NULL,
    temp_c REAL,
    pressure_hpa REAL,
    humidity_pct REAL,
    bme_ok INTEGER,
    in_clip INTEGER,
    PRIMARY KEY (device_id, run_id, utc)
);
CREATE TABLE IF NOT EXISTS events (
    device_id TEXT NOT NULL,
    run_id TEXT NOT NULL,
    clip_file TEXT NOT NULL,
    start_frame INTEGER NOT NULL,
    end_frame INTEGER NOT NULL,
    utc_start TEXT,
    utc_end TEXT,
    azimuth_deg REAL,
    confidence REAL,
    residual_samples REAL,
    peak_ratio REAL,
    snr_db REAL,
    refused INTEGER NOT NULL,
    reason TEXT,
    tendency_1h REAL,
    PRIMARY KEY (device_id, run_id, clip_file, start_frame, end_frame)
);
CREATE TABLE IF NOT EXISTS weather (
    source TEXT NOT NULL,
    latitude REAL NOT NULL,
    longitude REAL NOT NULL,
    elevation_m REAL,
    time_utc TEXT NOT NULL,
    surface_pressure REAL,
    pressure_msl REAL,
    temperature_c REAL,
    humidity_pct REAL,
    requested_lat REAL,
    requested_lon REAL,
    PRIMARY KEY (source, latitude, longitude, time_utc)
);
"""


def connect(data_dir: Path) -> sqlite3.Connection:
    data_dir = Path(data_dir)
    data_dir.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(data_dir / "bwr.db")
    conn.row_factory = sqlite3.Row
    conn.executescript(SCHEMA)
    return conn


def ingest(sd_root: Path, data_dir: Path) -> dict:
    sd_root = Path(sd_root)
    data_dir = Path(data_dir)
    conn = connect(data_dir)
    clip_csvs = sorted(sd_root.rglob("clips.csv"))
    if not clip_csvs and (sd_root / "clips.csv").is_file():
        clip_csvs = [sd_root / "clips.csv"]
    n_clips = 0
    n_flagged = 0
    for clips_csv in clip_csvs:
        device_id, run_id = _ids_for(clips_csv.parent)
        _ingest_run(conn, data_dir, clips_csv.parent, device_id, run_id)
        rows = conn.execute(
            "SELECT flagged FROM clips WHERE device_id=? AND run_id=?",
            (device_id, run_id),
        ).fetchall()
        n_clips += len(rows)
        n_flagged += sum(row["flagged"] for row in rows)
    conn.commit()
    conn.close()
    return {"clips": n_clips, "flagged": n_flagged}


def _ids_for(run_dir: Path) -> tuple[str, str]:
    parts = run_dir.parts
    if "BWR" in parts:
        index = parts.index("BWR")
        if index + 2 < len(parts):
            return parts[index + 1], parts[index + 2]
    meta = run_dir / "run.json"
    device = "unknown"
    if meta.is_file():
        try:
            device = json.loads(meta.read_text(encoding="utf-8")).get("device_id") or device
        except json.JSONDecodeError:
            pass
    return device, run_dir.name


def _ingest_run(conn, data_dir: Path, run_dir: Path, device_id: str, run_id: str) -> None:
    boot_path = run_dir / "boot_log.txt"
    boot_log = boot_path.read_text(encoding="utf-8", errors="replace") if boot_path.is_file() else ""
    meta = {}
    if (run_dir / "run.json").is_file():
        try:
            meta = json.loads((run_dir / "run.json").read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            meta = {}
    conn.execute("INSERT OR IGNORE INTO devices(device_id) VALUES (?)", (device_id,))
    conn.execute(
        """
        INSERT INTO runs(device_id, run_id, time_valid, fw_version, boot_log)
        VALUES (?, ?, ?, ?, ?)
        ON CONFLICT(device_id, run_id) DO UPDATE SET
            time_valid=excluded.time_valid,
            fw_version=excluded.fw_version,
            boot_log=excluded.boot_log
        """,
        (device_id, run_id, int(meta.get("time_valid") or 0), meta.get("fw_version"), boot_log),
    )
    sensors = run_dir / "sensors.csv"
    if sensors.is_file():
        with sensors.open(newline="", encoding="utf-8") as handle:
            for row in csv.DictReader(handle):
                conn.execute(
                    """
                    INSERT INTO sensor_rows(
                        device_id, run_id, utc, epoch_s, time_valid, temp_c,
                        pressure_hpa, humidity_pct, bme_ok, in_clip)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    ON CONFLICT(device_id, run_id, utc) DO UPDATE SET
                        epoch_s=excluded.epoch_s, time_valid=excluded.time_valid,
                        temp_c=excluded.temp_c, pressure_hpa=excluded.pressure_hpa,
                        humidity_pct=excluded.humidity_pct, bme_ok=excluded.bme_ok,
                        in_clip=excluded.in_clip
                    """,
                    (
                        device_id,
                        run_id,
                        row.get("utc") or "",
                        _int(row.get("epoch_s")),
                        _int(row.get("time_valid")),
                        _float(row.get("temp_c")),
                        _float(row.get("pressure_hpa")),
                        _float(row.get("humidity_pct")),
                        _int(row.get("bme_ok")),
                        _int(row.get("in_clip")),
                    ),
                )
    clips = run_dir / "clips.csv"
    with clips.open(newline="", encoding="utf-8") as handle:
        for row in csv.DictReader(handle):
            _ingest_clip(conn, data_dir, run_dir, device_id, run_id, row)


def _ingest_clip(conn, data_dir, run_dir, device_id, run_id, row: dict) -> None:
    name = row["file"]
    reasons = []
    if _int(row.get("overruns")) > 0:
        reasons.append("overruns")
    if _int(row.get("time_valid")) == 0:
        reasons.append("time_invalid")
    rms = [_float(row.get(f"rms_ch{i}")) for i in range(4)]
    if any(value is not None and value < SILENT_RMS for value in rms):
        silent = [str(i) for i, value in enumerate(rms) if value is not None and value < SILENT_RMS]
        reasons.append("silent ch" + ",".join(silent))
    wav_path = run_dir / name
    ch4_rel = ""
    mix_rel = ""
    if not wav_path.is_file():
        reasons.append("missing_wav")
    else:
        wav = read_wav(wav_path)
        stem = Path(name).stem
        ch4_rel = f"audio/{device_id}_{run_id}_{stem}_ch4.wav"
        mix_rel = f"audio/{device_id}_{run_id}_{stem}_mix.wav"
        write_wav(data_dir / ch4_rel, wav.samples, wav.sample_rate)
        mix = np.clip(np.mean(wav.samples.astype(np.float64), axis=1), -32768, 32767).astype(np.int16)
        write_wav(data_dir / mix_rel, mix, wav.sample_rate)
    flagged = 1 if reasons else 0
    conn.execute(
        """
        INSERT INTO clips(
            device_id, run_id, file, utc_start, epoch_start, time_valid,
            sample_rate_hz, channels, frames_written, expected_frames, overruns,
            max_write_latency_ms, ring_high_water_bytes,
            rms_ch0, rms_ch1, rms_ch2, rms_ch3, dc_ch0, dc_ch1, dc_ch2, dc_ch3,
            fw_version, flagged, flag_reason, ch4_relpath, mix_relpath)
        VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
        ON CONFLICT(device_id, run_id, file) DO UPDATE SET
            utc_start=excluded.utc_start, epoch_start=excluded.epoch_start,
            time_valid=excluded.time_valid, sample_rate_hz=excluded.sample_rate_hz,
            channels=excluded.channels, frames_written=excluded.frames_written,
            expected_frames=excluded.expected_frames, overruns=excluded.overruns,
            max_write_latency_ms=excluded.max_write_latency_ms,
            ring_high_water_bytes=excluded.ring_high_water_bytes,
            rms_ch0=excluded.rms_ch0, rms_ch1=excluded.rms_ch1,
            rms_ch2=excluded.rms_ch2, rms_ch3=excluded.rms_ch3,
            dc_ch0=excluded.dc_ch0, dc_ch1=excluded.dc_ch1,
            dc_ch2=excluded.dc_ch2, dc_ch3=excluded.dc_ch3,
            fw_version=excluded.fw_version, flagged=excluded.flagged,
            flag_reason=excluded.flag_reason, ch4_relpath=excluded.ch4_relpath,
            mix_relpath=excluded.mix_relpath
        """,
        (
            device_id,
            run_id,
            name,
            row.get("utc_start") or "",
            _int(row.get("epoch_start")),
            _int(row.get("time_valid")),
            _int(row.get("sample_rate_hz")),
            _int(row.get("channels")) or 4,
            _int(row.get("frames_written")),
            _int(row.get("expected_frames")),
            _int(row.get("overruns")),
            _int(row.get("max_write_latency_ms")),
            _int(row.get("ring_high_water_bytes")),
            rms[0],
            rms[1],
            rms[2],
            rms[3],
            _float(row.get("dc_ch0")),
            _float(row.get("dc_ch1")),
            _float(row.get("dc_ch2")),
            _float(row.get("dc_ch3")),
            row.get("fw_version") or "",
            flagged,
            ";".join(reasons),
            ch4_rel,
            mix_rel,
        ),
    )


def save_weather(conn: sqlite3.Connection, series_list) -> None:
    for series in series_list:
        for index, when in enumerate(series.times):
            stamp = when.strftime("%Y-%m-%dT%H:%M:%SZ")
            conn.execute(
                """
                INSERT INTO weather(
                    source, latitude, longitude, elevation_m, time_utc,
                    surface_pressure, pressure_msl, temperature_c, humidity_pct,
                    requested_lat, requested_lon)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(source, latitude, longitude, time_utc) DO UPDATE SET
                    elevation_m=excluded.elevation_m,
                    surface_pressure=excluded.surface_pressure,
                    pressure_msl=excluded.pressure_msl,
                    temperature_c=excluded.temperature_c,
                    humidity_pct=excluded.humidity_pct,
                    requested_lat=excluded.requested_lat,
                    requested_lon=excluded.requested_lon
                """,
                (
                    series.source,
                    series.latitude,
                    series.longitude,
                    series.elevation_m,
                    stamp,
                    series.surface_pressure[index],
                    series.pressure_msl[index],
                    series.temperature_c[index],
                    series.humidity_pct[index],
                    series.requested_lat,
                    series.requested_lon,
                ),
            )


def _int(value) -> int:
    if value is None or value == "":
        return 0
    return int(float(value))


def _float(value):
    if value is None or value == "":
        return None
    return float(value)
