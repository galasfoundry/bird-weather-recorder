"""Write a static dashboard. No server and no network at view time."""

from __future__ import annotations

import json
import math
import shutil
from datetime import datetime, timezone
from pathlib import Path

from bwr_server.ingest import connect
from bwr_server.riff import read_wav, write_wav
from bwr_server.weather import ATTRIBUTION, ATTRIBUTION_URL, CITATION, parse_time, trailing_tendency

TENDENCY_STEP = 0.2


def write_dashboard(data_dir: Path, out_dir: Path) -> dict:
    data_dir = Path(data_dir)
    out_dir = Path(out_dir)
    payload = payload_from_db(data_dir, out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    encoded = json.dumps(payload, allow_nan=False).replace("<", "\\u003c")
    (out_dir / "data.json").write_text(encoded + "\n", encoding="utf-8")
    (out_dir / "index.html").write_text(_page(payload, encoded), encoding="utf-8")
    vendor = _vendor_dir()
    target = out_dir / "vendor"
    if target.exists():
        shutil.rmtree(target)
    shutil.copytree(vendor, target)
    return payload


def payload_from_db(data_dir: Path, out_dir: Path) -> dict:
    conn = connect(data_dir)
    sensors = conn.execute(
        """
        SELECT utc, epoch_s, pressure_hpa, temp_c FROM sensor_rows
        WHERE bme_ok=1 AND time_valid=1 AND pressure_hpa IS NOT NULL
        ORDER BY epoch_s
        """
    ).fetchall()
    weather = conn.execute(
        """
        SELECT time_utc, pressure_msl, surface_pressure, requested_lat, requested_lon,
               latitude, longitude, elevation_m
        FROM weather ORDER BY time_utc
        """
    ).fetchall()
    clips = conn.execute("SELECT * FROM clips ORDER BY utc_start, file").fetchall()
    events = conn.execute("SELECT * FROM events ORDER BY utc_start, start_frame").fetchall()
    device = conn.execute("SELECT device_id FROM devices ORDER BY device_id LIMIT 1").fetchone()
    conn.close()

    bme_times, bme_values = _sensor_series(sensors)
    bath_times, bath_values, ring_groups = _weather_series(weather)
    tendency_bme = trailing_tendency(bme_times, bme_values, 1.0) if bme_times else []
    tendency_bme_3 = trailing_tendency(bme_times, bme_values, 3.0) if bme_times else []
    tendency_bath = trailing_tendency(bath_times, bath_values, 1.0) if bath_times else []
    tendency_bath_3 = trailing_tendency(bath_times, bath_values, 3.0) if bath_times else []

    audio_dir = out_dir / "audio"
    audio_dir.mkdir(parents=True, exist_ok=True)
    clip_markers = []
    for clip in clips:
        if not clip["mix_relpath"]:
            continue
        src = data_dir / clip["mix_relpath"]
        if not src.is_file():
            continue
        dest_name = Path(clip["mix_relpath"]).name
        shutil.copyfile(src, audio_dir / dest_name)
        when = _row_time(clip["utc_start"], clip["epoch_start"])
        clip_markers.append(
            {
                "t": None if when is None else int(when.timestamp()),
                "label": clip["file"],
                "audio": f"audio/{dest_name}",
                "flagged": bool(clip["flagged"]),
                "reason": clip["flag_reason"] or "",
            }
        )

    event_markers = []
    arrows = []
    for event in events:
        when = _row_time(event["utc_start"], None)
        audio_rel = _event_audio(data_dir, audio_dir, event)
        tendency = event["tendency_1h"]
        kind = _tendency_kind(tendency)
        event_markers.append(
            {
                "t": None if when is None else int(when.timestamp()),
                "label": "event",
                "audio": audio_rel,
                "azimuth_deg": event["azimuth_deg"],
                "confidence": event["confidence"],
                "refused": bool(event["refused"]),
                "tendency": kind,
            }
        )
        if event["azimuth_deg"] is not None and not event["refused"]:
            arrows.append(
                {
                    "azimuth_deg": float(event["azimuth_deg"]),
                    "confidence": float(event["confidence"] or 0),
                    "tendency": kind,
                    "audio": audio_rel,
                }
            )

    ring_snapshot = _snapshot(weather, _focus_time(clip_markers, event_markers))
    pressure_t, bme_col, bath_col = _align(bme_times, bme_values, bath_times, bath_values)
    tend_t, bme_1, bath_1 = _align(bme_times, tendency_bme, bath_times, tendency_bath)
    _, bme_3, bath_3 = _align(bme_times, tendency_bme_3, bath_times, tendency_bath_3)
    return {
        "device_id": None if device is None else device["device_id"],
        "attribution": {"text": ATTRIBUTION, "url": ATTRIBUTION_URL, "citation": CITATION},
        "pressure": {
            "t": [int(item.timestamp()) for item in pressure_t],
            "bme280_hpa": bme_col,
            "bath_msl_hpa": bath_col,
        },
        "tendency": {
            "t": [int(item.timestamp()) for item in tend_t],
            "bme_1h": bme_1,
            "bme_3h": bme_3,
            "bath_1h": bath_1,
            "bath_3h": bath_3,
        },
        "clips": clip_markers,
        "events": event_markers,
        "arrows": arrows,
        "ring": ring_snapshot,
        "ring_series": [
            {
                "label": label,
                "t": [int(item.timestamp()) for item in times],
                "hpa": values,
            }
            for label, (times, values) in sorted(ring_groups.items())
        ],
    }


def _vendor_dir() -> Path:
    candidate = Path(__file__).resolve().parents[2] / "dashboard" / "vendor"
    if not candidate.is_dir():
        raise FileNotFoundError(f"missing {candidate}")
    return candidate


def _sensor_series(rows):
    times = []
    values = []
    for row in rows:
        when = _row_time(row["utc"], row["epoch_s"])
        if when is None:
            continue
        times.append(when)
        values.append(float(row["pressure_hpa"]))
    return times, values


def _weather_series(rows):
    bath_times = []
    bath_values = []
    groups: dict[str, tuple[list, list]] = {}
    for row in rows:
        when = parse_time(row["time_utc"])
        if _is_bath(row["requested_lat"], row["requested_lon"]):
            if row["pressure_msl"] is not None:
                bath_times.append(when)
                bath_values.append(float(row["pressure_msl"]))
        else:
            label = _ring_label(row["requested_lat"], row["requested_lon"])
            times, values = groups.setdefault(label, ([], []))
            if row["pressure_msl"] is not None:
                times.append(when)
                values.append(float(row["pressure_msl"]))
    return bath_times, bath_values, groups


def _is_bath(lat, lon) -> bool:
    return lat is not None and lon is not None and abs(lat - 51.38) < 0.05 and abs(lon + 2.36) < 0.05


def _ring_label(lat, lon) -> str:
    return f"{lat:.3f}, {lon:.3f}"


def _align(times_a, values_a, times_b, values_b):
    stamps = sorted(set(times_a) | set(times_b))
    map_a = dict(zip(times_a, values_a))
    map_b = dict(zip(times_b, values_b))
    return stamps, [map_a.get(item) for item in stamps], [map_b.get(item) for item in stamps]


def _row_time(text, epoch):
    if epoch:
        return datetime.fromtimestamp(int(epoch), tz=timezone.utc)
    if text and not str(text).startswith("boot"):
        try:
            return parse_time(text)
        except ValueError:
            return None
    return None


def _event_audio(data_dir: Path, audio_dir: Path, event) -> str:
    clip = event["clip_file"]
    name = f"event_{Path(clip).stem}_{event['start_frame']}.wav"
    mix_name = f"{event['device_id']}_{event['run_id']}_{Path(clip).stem}_mix.wav"
    mix_path = data_dir / "audio" / mix_name
    if mix_path.is_file():
        wav = read_wav(mix_path)
        piece = wav.samples[event["start_frame"] : event["end_frame"]]
        if len(piece):
            write_wav(audio_dir / name, piece.reshape(-1), wav.sample_rate)
            return f"audio/{name}"
    return f"audio/{mix_name}"


def _tendency_kind(value) -> str:
    if value is None or abs(value) < TENDENCY_STEP:
        return "steady"
    return "rising" if value > 0 else "falling"


def _focus_time(clips, events):
    for item in events + clips:
        if item["t"]:
            return datetime.fromtimestamp(item["t"], tz=timezone.utc)
    return None


def _snapshot(rows, focus):
    if focus is None or not rows:
        return []
    best = None
    best_dt = None
    for row in rows:
        when = parse_time(row["time_utc"])
        delta = abs((when - focus).total_seconds())
        if best_dt is None or delta < best_dt:
            best = when
            best_dt = delta
    if best is None:
        return []
    shot = []
    for row in rows:
        when = parse_time(row["time_utc"])
        if abs((when - best).total_seconds()) > 1:
            continue
        shot.append(
            {
                "lat": row["latitude"],
                "lon": row["longitude"],
                "requested_lat": row["requested_lat"],
                "requested_lon": row["requested_lon"],
                "elevation_m": row["elevation_m"],
                "pressure_msl": row["pressure_msl"],
                "time_utc": row["time_utc"],
            }
        )
    shot.sort(key=lambda item: (item["requested_lat"] or 0, item["requested_lon"] or 0), reverse=True)
    return shot


def _page(payload: dict, encoded: str) -> str:
    markers = []
    for clip in payload["clips"]:
        label = "Recording" if not clip["flagged"] else "Recording (flagged)"
        markers.append(
            f'<button type="button" class="marker" data-audio="{clip["audio"]}">{label}</button>'
        )
    for event in payload["events"]:
        if not event["audio"]:
            continue
        markers.append(
            f'<button type="button" class="marker event" data-audio="{event["audio"]}">Sound</button>'
        )
    arrows = []
    for arrow in payload["arrows"]:
        rad = math.radians(arrow["azimuth_deg"])
        x2 = 110 + math.sin(rad) * 70
        y2 = 110 - math.cos(rad) * 70
        arrows.append(
            "<line class=\"arrow {kind}\" data-azimuth=\"{az:.1f}\" x1=\"110\" y1=\"110\" "
            "x2=\"{x2:.1f}\" y2=\"{y2:.1f}\" />".format(
                kind=arrow["tendency"], az=arrow["azimuth_deg"], x2=x2, y2=y2
            )
        )
    ring_rows = []
    for row in payload["ring"]:
        pressure = "" if row["pressure_msl"] is None else f"{row['pressure_msl']:.1f}"
        ring_rows.append(
            "<tr><td>{lat:.2f}, {lon:.2f}</td><td>{elev}</td><td>{pressure}</td></tr>".format(
                lat=row["requested_lat"],
                lon=row["requested_lon"],
                elev="" if row["elevation_m"] is None else f"{row['elevation_m']:.0f} m",
                pressure=pressure,
            )
        )
    options = ['<option value="">Bath mean sea level</option>']
    for index, series in enumerate(payload["ring_series"]):
        options.append(f'<option value="{index}">{series["label"]}</option>')
    marker_html = "\n".join(markers) or "<p>No recordings in this sample.</p>"
    arrow_html = "\n".join(arrows)
    return f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>Bird weather recorder</title>
  <link rel="stylesheet" href="vendor/uPlot.min.css">
  <style>
    body {{ margin: 0; font-family: Georgia, "Iowan Old Style", serif; color: #1c2430; background: #f4f1ea; }}
    main {{ max-width: 920px; margin: 0 auto; padding: 24px 16px 48px; }}
    h1 {{ font-size: 1.8rem; margin-bottom: 0.2rem; }}
    h2 {{ font-size: 1.15rem; margin: 0 0 8px; }}
    p.lead {{ max-width: 40rem; line-height: 1.45; }}
    section {{ background: #fffdf8; border: 1px solid #e4dccb; border-radius: 10px; padding: 16px; margin: 16px 0; }}
    .marker {{ margin: 0 8px 8px 0; padding: 6px 10px; border-radius: 999px; border: 1px solid #1d4e89; background: #fff; cursor: pointer; }}
    .marker.event {{ border-color: #9a3412; }}
    audio {{ width: 100%; margin-top: 8px; }}
    table {{ border-collapse: collapse; width: 100%; font-size: 0.92rem; }}
    td, th {{ text-align: left; padding: 4px 8px; border-bottom: 1px solid #e4dccb; }}
    footer {{ font-size: 0.9rem; line-height: 1.4; }}
    .arrow {{ stroke-width: 3; stroke-linecap: round; }}
    .arrow.falling {{ stroke: #1d4e89; }}
    .arrow.rising {{ stroke: #9a3412; }}
    .arrow.steady {{ stroke: #57534e; }}
    select {{ margin-bottom: 8px; }}
  </style>
</head>
<body>
<main>
  <h1>Bird weather recorder</h1>
  <p class="lead">Pressure at the recorder, pressure from the weather model, and the direction of sounds in the recordings. This page is a file. It does not need the internet.</p>

  <section id="panel-pressure">
    <h2>Pressure</h2>
    <label for="ring-select">Also show a distant point</label>
    <select id="ring-select">{"".join(options)}</select>
    <div id="pressure-plot"></div>
  </section>

  <section id="panel-tendency">
    <h2>Rate of change (dP/dt)</h2>
    <p>Trailing change in hPa per hour. The 3 hour line is the usual weather-map window.</p>
    <div id="tendency-plot"></div>
  </section>

  <section id="panel-timeline">
    <h2>Recordings</h2>
    <p>Choose a recording or a sound to play it. The file is a normal one-channel recording, so the browser can play it.</p>
    <div id="markers">{marker_html}</div>
    <audio id="player" controls></audio>
  </section>

  <section id="panel-direction">
    <h2>Direction</h2>
    <p>Each arrow is a sound the recorder was confident about. Up is north. Blue is falling pressure, brown is rising, grey is steady. Quiet or unclear sounds are left off the compass.</p>
    <svg id="compass" viewBox="0 0 220 220" width="220" height="220" role="img" aria-label="Compass of sound directions">
      <circle cx="110" cy="110" r="84" fill="none" stroke="#e4dccb" stroke-width="2"></circle>
      <text x="110" y="22" text-anchor="middle" font-size="14">N</text>
      <text x="198" y="114" text-anchor="middle" font-size="14">E</text>
      <text x="110" y="206" text-anchor="middle" font-size="14">S</text>
      <text x="18" y="114" text-anchor="middle" font-size="14">W</text>
      {arrow_html}
    </svg>
  </section>

  <section id="panel-ring">
    <h2>Distant pressure</h2>
    <p>Mean sea-level pressure at Bath and the ring of points, at the hour nearest the first recording. The coordinates are the weather-model cell, not the exact place that was asked for.</p>
    <table>
      <thead><tr><th>Asked for</th><th>Height</th><th>hPa</th></tr></thead>
      <tbody>{"".join(ring_rows)}</tbody>
    </table>
  </section>

  <footer id="attribution">
    <p><a href="{ATTRIBUTION_URL}">{ATTRIBUTION}</a>. {CITATION}</p>
    <p>The free Open-Meteo service is for non-commercial use only. Selling this data, this page, or a product that depends on it needs a paid Open-Meteo plan. The historical APIs need the Professional plan.</p>
  </footer>
</main>
<script type="application/json" id="bwr-data">{encoded}</script>
<script src="vendor/uPlot.iife.min.js"></script>
<script>
const data = JSON.parse(document.getElementById("bwr-data").textContent);
const width = Math.max(320, Math.min(860, document.getElementById("panel-pressure").clientWidth - 32));
function gaps(label, colour) {{
  return {{ label: label, stroke: colour, width: 2, spanGaps: false }};
}}
const pressurePlot = new uPlot({{
  width: width, height: 280,
  scales: {{ x: {{ time: true }} }},
  series: [ {{}}, gaps("Recorder hPa", "#9a3412"), gaps("Bath mean sea level", "#1d4e89") ],
  axes: [ {{}}, {{ label: "hPa" }} ]
}}, [data.pressure.t, data.pressure.bme280_hpa, data.pressure.bath_msl_hpa], document.getElementById("pressure-plot"));
new uPlot({{
  width: width, height: 240,
  scales: {{ x: {{ time: true }} }},
  series: [
    {{}},
    gaps("Recorder 1 h", "#9a3412"),
    gaps("Recorder 3 h", "#c2410c"),
    gaps("Bath 1 h", "#1d4e89"),
    gaps("Bath 3 h", "#0369a1")
  ],
  axes: [ {{}}, {{ label: "hPa/h" }} ]
}}, [data.tendency.t, data.tendency.bme_1h, data.tendency.bme_3h, data.tendency.bath_1h, data.tendency.bath_3h], document.getElementById("tendency-plot"));
document.getElementById("ring-select").addEventListener("change", function (event) {{
  const value = event.target.value;
  if (value === "") {{
    if (pressurePlot.series.length > 3) {{
      pressurePlot.delSeries(3);
      pressurePlot.setData([data.pressure.t, data.pressure.bme280_hpa, data.pressure.bath_msl_hpa]);
    }}
    return;
  }}
  const series = data.ring_series[Number(value)];
  const column = data.pressure.t.map(function (t) {{
    const index = series.t.indexOf(t);
    return index < 0 ? null : series.hpa[index];
  }});
  if (pressurePlot.series.length > 3) pressurePlot.delSeries(3);
  pressurePlot.addSeries(gaps(series.label, "#3f6212"));
  pressurePlot.setData([data.pressure.t, data.pressure.bme280_hpa, data.pressure.bath_msl_hpa, column]);
}});
document.getElementById("markers").addEventListener("click", function (event) {{
  const button = event.target.closest(".marker");
  if (!button) return;
  const player = document.getElementById("player");
  player.src = button.getAttribute("data-audio");
  player.play();
}});
</script>
</body>
</html>
"""
