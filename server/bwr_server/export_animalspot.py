"""Write mono clips named the way ANIMAL-SPOT expects.

The naming rule is followed. No code is copied from ANIMAL-SPOT, which is GPL-3.0.
Phase 1 has no human labels, so the class is ``unlabelled``. A later labelling
step can rename files. ``_`` is refused inside any of the six name elements.

``TAPENAME`` is ``<device>-<YYYYMMDD>`` with no underscore, so one day stays in
one train/validation/test partition. Times are milliseconds since 00:00:00 UTC.
"""

from __future__ import annotations

import csv
import json
from datetime import datetime, timezone
from pathlib import Path

import numpy as np

from bwr_server.ingest import connect
from bwr_server.riff import read_wav, write_wav
from bwr_server.weather import parse_time

TENDENCY_HPA_PER_H = 0.2


def animalspot_filename(class_and_label: str, ident: int, year: int, tape: str,
                        start_ms: int, end_ms: int) -> str:
    parts = [class_and_label, str(ident), str(year), tape, str(int(start_ms)), str(int(end_ms))]
    if "-" not in class_and_label:
        raise ValueError("CLASSNAME must contain a '-' before the label text")
    for part in parts:
        if "_" in part:
            raise ValueError(f"underscore is not allowed inside a name element: {part}")
    return "_".join(parts) + ".wav"


def context_label(azimuth, tendency_1h) -> str:
    if azimuth is None:
        az = "azna"
    else:
        az = f"az{int(round(azimuth)) % 360:03d}"
    if tendency_1h is None or abs(tendency_1h) < TENDENCY_HPA_PER_H:
        trend = "psteady"
    elif tendency_1h > 0:
        trend = "prise"
    else:
        trend = "pfall"
    return f"unlabelled-{az}-{trend}"


def export_animalspot(data_dir: Path, out_dir: Path) -> list[str]:
    data_dir = Path(data_dir)
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    conn = connect(data_dir)
    rows = conn.execute(
        """
        SELECT e.*, c.ch4_relpath, c.sample_rate_hz, c.file AS clip_file
        FROM events e
        JOIN clips c
          ON c.device_id=e.device_id AND c.run_id=e.run_id AND c.file=e.clip_file
        WHERE e.utc_start IS NOT NULL AND e.utc_start != ''
        ORDER BY e.utc_start, e.start_frame
        """
    ).fetchall()
    names = []
    manifest = []
    for ident, row in enumerate(rows, start=1):
        when = parse_time(row["utc_start"])
        end = parse_time(row["utc_end"]) if row["utc_end"] else when
        tape = f"{row['device_id']}-{when:%Y%m%d}"
        label = context_label(row["azimuth_deg"], row["tendency_1h"])
        start_ms = _ms_of_day(when)
        end_ms = _ms_of_day(end)
        if end_ms <= start_ms:
            end_ms = start_ms + 1
        filename = animalspot_filename(label, ident, when.year, tape, start_ms, end_ms)
        wav = read_wav(data_dir / row["ch4_relpath"])
        piece = wav.samples[row["start_frame"] : row["end_frame"]]
        if len(piece) == 0:
            continue
        channel = int(np.argmax(np.sqrt(np.mean(piece.astype(np.float64) ** 2, axis=0))))
        mono = piece[:, channel]
        write_wav(out_dir / filename, mono, wav.sample_rate)
        names.append(filename)
        weather = _weather_context(conn, when)
        manifest.append(
            {
                "filename": filename,
                "clip_file": row["clip_file"],
                "utc_start": row["utc_start"],
                "utc_end": row["utc_end"] or "",
                "azimuth_deg": "" if row["azimuth_deg"] is None else f"{row['azimuth_deg']:.1f}",
                "doa_confidence": "" if row["confidence"] is None else f"{row['confidence']:.3f}",
                "refused": row["refused"],
                "local_pressure_hpa": weather["local_pressure_hpa"],
                "tendency_1h_hpa": "" if row["tendency_1h"] is None else f"{row['tendency_1h']:.3f}",
                "tendency_3h_hpa": weather["tendency_3h_hpa"],
                "pressure_msl_bath": weather["pressure_msl_bath"],
                "temperature_c": weather["temperature_c"],
                "humidity_pct": weather["humidity_pct"],
                "ring_pressure_msl_json": weather["ring_json"],
            }
        )
    fieldnames = [
        "filename", "clip_file", "utc_start", "utc_end", "azimuth_deg", "doa_confidence",
        "refused", "local_pressure_hpa", "tendency_1h_hpa", "tendency_3h_hpa",
        "pressure_msl_bath", "temperature_c", "humidity_pct", "ring_pressure_msl_json",
    ]
    with (out_dir / "manifest.csv").open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(manifest)
    conn.close()
    return names


def _ms_of_day(when: datetime) -> int:
    when = when.astimezone(timezone.utc)
    midnight = when.replace(hour=0, minute=0, second=0, microsecond=0)
    return int((when - midnight).total_seconds() * 1000)


def _weather_context(conn, when: datetime) -> dict:
    epoch = int(when.timestamp())
    sensors = conn.execute(
        "SELECT utc, epoch_s, pressure_hpa, temp_c, humidity_pct FROM sensor_rows WHERE bme_ok=1"
    ).fetchall()
    # Prefer the epoch column. Fall back to parsing utc.
    def sensor_epoch(row):
        if row["epoch_s"]:
            return int(row["epoch_s"])
        if row["utc"] and not str(row["utc"]).startswith("boot"):
            return int(parse_time(row["utc"]).timestamp())
        return None

    def nearest_sensor(target):
        best = None
        best_dt = None
        for row in sensors:
            stamp = sensor_epoch(row)
            if stamp is None:
                continue
            delta = abs(stamp - target)
            if best_dt is None or delta < best_dt:
                best = row
                best_dt = delta
        if best is None or best_dt is None or best_dt > 3 * 3600:
            return None
        return best

    local = nearest_sensor(epoch)
    earlier = nearest_sensor(epoch - 3 * 3600)
    tendency_3h = ""
    if local and earlier and local["pressure_hpa"] is not None and earlier["pressure_hpa"] is not None:
        tendency_3h = f"{(float(local['pressure_hpa']) - float(earlier['pressure_hpa'])) / 3.0:.3f}"
    weather_rows = conn.execute(
        "SELECT time_utc, pressure_msl, requested_lat, requested_lon FROM weather"
    ).fetchall()
    by_time: dict[str, list] = {}
    for row in weather_rows:
        by_time.setdefault(row["time_utc"], []).append(row)
    best_time = None
    best_dt = None
    for stamp in by_time:
        delta = abs(int(parse_time(stamp).timestamp()) - epoch)
        if best_dt is None or delta < best_dt:
            best_time = stamp
            best_dt = delta
    ring = {}
    bath = None
    if best_time is not None and best_dt is not None and best_dt <= 3 * 3600:
        for row in by_time[best_time]:
            if row["pressure_msl"] is None:
                continue
            ring[f"{row['requested_lat']:.3f},{row['requested_lon']:.3f}"] = row["pressure_msl"]
            if abs(row["requested_lat"] - 51.38) < 0.2 and abs(row["requested_lon"] + 2.36) < 0.2:
                bath = row["pressure_msl"]
    return {
        "local_pressure_hpa": "" if not local or local["pressure_hpa"] is None else f"{float(local['pressure_hpa']):.2f}",
        "temperature_c": "" if not local or local["temp_c"] is None else f"{float(local['temp_c']):.2f}",
        "humidity_pct": "" if not local or local["humidity_pct"] is None else f"{float(local['humidity_pct']):.1f}",
        "tendency_3h_hpa": tendency_3h,
        "pressure_msl_bath": "" if bath is None else f"{float(bath):.2f}",
        "ring_json": json.dumps(ring, sort_keys=True),
    }
