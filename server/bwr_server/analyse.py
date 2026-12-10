"""Find sound events and estimate a horizontal direction for each one."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from pathlib import Path

from bwr_server.doa import estimate_azimuth
from bwr_server.events import detect_events
from bwr_server.ingest import connect
from bwr_server.layout import load_layout
from bwr_server.riff import read_wav
from bwr_server.weather import parse_time


def analyse(data_dir: Path, array_path: Path | None = None) -> int:
    data_dir = Path(data_dir)
    positions, heading, _spacing = load_layout(array_path)
    conn = connect(data_dir)
    clips = conn.execute("SELECT * FROM clips WHERE flagged = 0 ORDER BY utc_start, file").fetchall()
    written = 0
    for clip in clips:
        if not clip["ch4_relpath"]:
            continue
        wav = read_wav(data_dir / clip["ch4_relpath"])
        found = detect_events(wav.samples, wav.sample_rate)
        conn.execute(
            "DELETE FROM events WHERE device_id=? AND run_id=? AND clip_file=?",
            (clip["device_id"], clip["run_id"], clip["file"]),
        )
        clip_start = _clip_start(clip)
        for event in found:
            window = wav.samples[event.start_frame : event.end_frame]
            if len(window) < 16:
                continue
            temp = _nearest_temp(conn, clip, clip_start, event.start_frame, wav.sample_rate)
            fix = estimate_azimuth(
                window,
                wav.sample_rate,
                positions,
                temperature_c=20.0 if temp is None else temp,
                heading_offset_deg=heading,
                snr_db=event.snr_db,
            )
            utc_start, utc_end, epoch = _event_times(clip_start, event, wav.sample_rate)
            tendency = _tendency(conn, clip, epoch)
            confidence = 0.0 if fix.refused else max(0.0, min(1.0, (fix.peak_ratio - 1.0) / 12.0))
            conn.execute(
                """
                INSERT INTO events(
                    device_id, run_id, clip_file, start_frame, end_frame,
                    utc_start, utc_end, azimuth_deg, confidence, residual_samples,
                    peak_ratio, snr_db, refused, reason, tendency_1h)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    clip["device_id"],
                    clip["run_id"],
                    clip["file"],
                    event.start_frame,
                    event.end_frame,
                    utc_start,
                    utc_end,
                    fix.azimuth_deg,
                    confidence,
                    fix.residual_samples,
                    fix.peak_ratio,
                    event.snr_db,
                    1 if fix.refused else 0,
                    fix.reason,
                    tendency,
                ),
            )
            written += 1
    conn.commit()
    conn.close()
    return written


def _clip_start(clip):
    if clip["epoch_start"]:
        return datetime.fromtimestamp(int(clip["epoch_start"]), tz=timezone.utc)
    text = clip["utc_start"] or ""
    if text.startswith("boot") or not text:
        return None
    return parse_time(text)


def _event_times(clip_start, event, sample_rate):
    if clip_start is None:
        return None, None, None
    start = clip_start + timedelta(seconds=event.start_frame / sample_rate)
    end = clip_start + timedelta(seconds=event.end_frame / sample_rate)
    return _iso(start), _iso(end), int(start.timestamp())


def _iso(when: datetime) -> str:
    return when.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _nearest_temp(conn, clip, clip_start, start_frame, sample_rate):
    if clip_start is None:
        return None
    epoch = int((clip_start + timedelta(seconds=start_frame / sample_rate)).timestamp())
    row = conn.execute(
        """
        SELECT temp_c, epoch_s FROM sensor_rows
        WHERE device_id=? AND run_id=? AND bme_ok=1 AND temp_c IS NOT NULL
        ORDER BY ABS(COALESCE(epoch_s, 0) - ?) LIMIT 1
        """,
        (clip["device_id"], clip["run_id"], epoch),
    ).fetchone()
    if row is None or abs((row["epoch_s"] or 0) - epoch) > 600:
        return None
    return float(row["temp_c"])


def _tendency(conn, clip, epoch):
    if epoch is None:
        return None
    now = _pressure_at(conn, clip, epoch)
    then = _pressure_at(conn, clip, epoch - 3600)
    if now is None or then is None:
        return None
    return now - then


def _pressure_at(conn, clip, epoch):
    row = conn.execute(
        """
        SELECT pressure_hpa, epoch_s FROM sensor_rows
        WHERE device_id=? AND run_id=? AND bme_ok=1 AND pressure_hpa IS NOT NULL
        ORDER BY ABS(COALESCE(epoch_s, 0) - ?) LIMIT 1
        """,
        (clip["device_id"], clip["run_id"], epoch),
    ).fetchone()
    if row is None or abs((row["epoch_s"] or 0) - epoch) > 900:
        return None
    return float(row["pressure_hpa"])
