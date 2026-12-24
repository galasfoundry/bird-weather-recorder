"""Command line for ingest, weather, direction, export and the dashboard."""

from __future__ import annotations

import argparse
from datetime import datetime
from pathlib import Path

from bwr_server.analyse import analyse
from bwr_server.dashboard_build import write_dashboard
from bwr_server.demo import build_demo
from bwr_server.export_animalspot import export_animalspot
from bwr_server.ingest import connect, ingest, save_weather
from bwr_server.weather import BATH_LAT, BATH_LON, OpenMeteoClient, ring_points


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="bwr_server")
    sub = parser.add_subparsers(dest="cmd", required=True)

    ingest_p = sub.add_parser("ingest", help="Read a folder copied from the SD card")
    ingest_p.add_argument("--sd", required=True, type=Path)
    ingest_p.add_argument("--data", required=True, type=Path)

    weather_p = sub.add_parser("weather", help="Fetch Open-Meteo for Bath and the ring")
    weather_p.add_argument("--data", required=True, type=Path)
    weather_p.add_argument("--start", required=True, help="YYYY-MM-DD")
    weather_p.add_argument("--end", required=True, help="YYYY-MM-DD")
    weather_p.add_argument("--cache", type=Path, default=None)

    analyse_p = sub.add_parser("analyse", help="Find sounds and estimate direction")
    analyse_p.add_argument("--data", required=True, type=Path)
    analyse_p.add_argument("--array", type=Path, default=None)

    export_p = sub.add_parser("export", help="Write ANIMAL-SPOT style mono clips")
    export_p.add_argument("--format", required=True, choices=["animalspot"])
    export_p.add_argument("--data", required=True, type=Path)
    export_p.add_argument("--out", required=True, type=Path)

    dash_p = sub.add_parser("dashboard", help="Write the static dashboard")
    dash_p.add_argument("--data", required=True, type=Path)
    dash_p.add_argument("--out", required=True, type=Path)

    demo_p = sub.add_parser("demo", help="Build the sample dashboard with no network")
    demo_p.add_argument("--out", required=True, type=Path)

    args = parser.parse_args(argv)
    if args.cmd == "ingest":
        report = ingest(args.sd, args.data)
        print(f"clips {report['clips']}, flagged {report['flagged']}")
    elif args.cmd == "weather":
        start = datetime.strptime(args.start, "%Y-%m-%d").date()
        end = datetime.strptime(args.end, "%Y-%m-%d").date()
        points = [(BATH_LAT, BATH_LON)] + [(item[2], item[3]) for item in ring_points()]
        cache = args.cache or (args.data / "weather_cache")
        client = OpenMeteoClient(cache_dir=cache)
        series = client.get(points, start, end)
        conn = connect(args.data)
        save_weather(conn, series)
        conn.commit()
        conn.close()
        print(f"stored {len(series)} series")
    elif args.cmd == "analyse":
        count = analyse(args.data, args.array)
        print(f"events {count}")
    elif args.cmd == "export":
        names = export_animalspot(args.data, args.out)
        print(f"wrote {len(names)} clips")
    elif args.cmd == "dashboard":
        write_dashboard(args.data, args.out)
        print(f"wrote {args.out / 'index.html'}")
    elif args.cmd == "demo":
        build_demo(args.out)
        print(f"wrote {args.out / 'index.html'}")
    return 0
