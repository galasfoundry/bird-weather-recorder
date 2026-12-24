"""Open-Meteo client for Bath and a ring of distant points.

The free tier needs no API key. It is CC BY 4.0 and non-commercial only.
Calls go through an injectable ``fetch`` so tests never touch the network.
Repeated calls are served from a disk cache keyed by the URL.

Pressure tendency is the trailing difference, in hPa per hour:
``(P(t) - P(t - window)) / window``. The 3 hour window is the synoptic one.
It is trailing (uses only the past) rather than centred.
"""

from __future__ import annotations

import hashlib
import json
import math
import time
import urllib.error
import urllib.request
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

EARTH_RADIUS_KM = 6371.0088
BATH_LAT = 51.38
BATH_LON = -2.36
BEARINGS = ("N", "NE", "E", "SE", "S", "SW", "W", "NW")
DISTANCES_KM = (50, 100, 200)

ARCHIVE_HOST = "https://archive-api.open-meteo.com/v1/archive"
FORECAST_HOST = "https://api.open-meteo.com/v1/forecast"
HISTORICAL_FORECAST_HOST = "https://historical-forecast-api.open-meteo.com/v1/forecast"

HOURLY_VARS = "surface_pressure,pressure_msl,temperature_2m,relative_humidity_2m"
USER_AGENT = (
    "bird-weather-recorder/0.1 (research; non-commercial; "
    "+https://github.com/galasfoundry/bird-weather-recorder)"
)
ATTRIBUTION = "Weather data by Open-Meteo.com (CC BY 4.0)"
ATTRIBUTION_URL = "https://open-meteo.com/"
CITATION = (
    "Zippenfenig, P. (2023). Open-Meteo.com Weather API. "
    "https://doi.org/10.5281/zenodo.7970649"
)

# Back off when fewer than this many calls remain in the current window.
LOW_REMAINING = 10.0


def request_headers() -> dict[str, str]:
    return {"User-Agent": USER_AGENT, "Accept": "application/json"}


@dataclass
class FetchResult:
    status: int
    body: bytes
    headers: dict[str, str] = field(default_factory=dict)


@dataclass
class WeatherSeries:
    source: str
    requested_lat: float
    requested_lon: float
    latitude: float
    longitude: float
    elevation_m: float
    times: list[datetime]
    surface_pressure: list[float | None]
    pressure_msl: list[float | None]
    temperature_c: list[float | None]
    humidity_pct: list[float | None]


def urllib_fetch(url: str, timeout: float = 60.0) -> FetchResult:
    req = urllib.request.Request(url, headers=request_headers())
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return FetchResult(resp.status, resp.read(), dict(resp.headers.items()))
    except urllib.error.HTTPError as exc:
        return FetchResult(exc.code, exc.read(), dict(exc.headers.items()))


def destination(lat: float, lon: float, distance_km: float, bearing_deg: float,
                radius_km: float = EARTH_RADIUS_KM) -> tuple[float, float]:
    """Point reached by travelling ``distance_km`` on a bearing from north."""
    lat1 = math.radians(lat)
    lon1 = math.radians(lon)
    ang = distance_km / radius_km
    brg = math.radians(bearing_deg)
    lat2 = math.asin(
        math.sin(lat1) * math.cos(ang) + math.cos(lat1) * math.sin(ang) * math.cos(brg)
    )
    lon2 = lon1 + math.atan2(
        math.sin(brg) * math.sin(ang) * math.cos(lat1),
        math.cos(ang) - math.sin(lat1) * math.sin(lat2),
    )
    return math.degrees(lat2), math.degrees(lon2)


def ring_points(
    lat: float = BATH_LAT,
    lon: float = BATH_LON,
    distances: tuple[int, ...] = DISTANCES_KM,
    bearings: tuple[str, ...] = BEARINGS,
) -> list[tuple[int, str, float, float]]:
    """24 points. Lat/lon rounded to 0.001 degree, about 100 m."""
    names = {name: index * 45 for index, name in enumerate(bearings)}
    points = []
    for distance in distances:
        for name in bearings:
            plat, plon = destination(lat, lon, distance, names[name])
            points.append((distance, name, round(plat, 3), round(plon, 3)))
    return points


def _fmt_num(value: float) -> str:
    text = f"{value:.6f}".rstrip("0").rstrip(".")
    if text in ("", "-0"):
        return "0"
    return text


def _header(headers: dict[str, str], name: str) -> str | None:
    for key, value in headers.items():
        if key.lower() == name.lower():
            return value
    return None


def plan_calls(start: date, end: date, today: date) -> list[dict]:
    """Which endpoint covers this range.

    ERA5 archive is used for days older than 5 days (the archive's update lag).
    More recent days use the live forecast endpoint with ``past_days``.
    A range that crosses the cut is split.
    """
    if end < start:
        raise ValueError("end is before start")
    archive_last = today - timedelta(days=6)
    calls = []
    if start <= archive_last:
        archive_end = min(end, archive_last)
        calls.append({"source": "era5_archive", "host": ARCHIVE_HOST, "start": start, "end": archive_end})
    if end > archive_last:
        recent_start = max(start, archive_last + timedelta(days=1))
        past_days = max(0, (today - recent_start).days)
        if past_days > 92:
            raise ValueError("forecast past_days cannot exceed 92; split the request")
        forecast_days = max(1, (end - today).days + 1)
        calls.append(
            {
                "source": "forecast",
                "host": FORECAST_HOST,
                "start": recent_start,
                "end": end,
                "past_days": past_days,
                "forecast_days": forecast_days,
            }
        )
    return calls


def build_url(call: dict, points: list[tuple[float, float]]) -> str:
    lats = ",".join(_fmt_num(lat) for lat, _lon in points)
    lons = ",".join(_fmt_num(lon) for _lat, lon in points)
    query = {
        "latitude": lats,
        "longitude": lons,
        "hourly": HOURLY_VARS,
        "timezone": "UTC",
        "cell_selection": "nearest",
    }
    if call["source"] == "era5_archive":
        query["start_date"] = call["start"].isoformat()
        query["end_date"] = call["end"].isoformat()
    else:
        query["past_days"] = str(call["past_days"])
        query["forecast_days"] = str(call["forecast_days"])
    parts = [f"{key}={value}" for key, value in query.items()]
    return call["host"] + "?" + "&".join(parts)


def parse_time(text: str) -> datetime:
    raw = text[:-1] if text.endswith("Z") else text
    if len(raw) == 16:
        raw = raw + ":00"
    parsed = datetime.fromisoformat(raw)
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc)


def _num_list(values) -> list[float | None]:
    out = []
    for value in values:
        if value is None:
            out.append(None)
        else:
            out.append(float(value))
    return out


def parse_payload(payload, source: str, requested: list[tuple[float, float]]) -> list[WeatherSeries]:
    rows = payload if isinstance(payload, list) else [payload]
    if len(rows) != len(requested):
        raise ValueError(f"expected {len(requested)} locations, got {len(rows)}")
    series = []
    for (req_lat, req_lon), row in zip(requested, rows):
        hourly = row["hourly"]
        series.append(
            WeatherSeries(
                source=source,
                requested_lat=req_lat,
                requested_lon=req_lon,
                latitude=float(row["latitude"]),
                longitude=float(row["longitude"]),
                elevation_m=float(row["elevation"]),
                times=[parse_time(item) for item in hourly["time"]],
                surface_pressure=_num_list(hourly["surface_pressure"]),
                pressure_msl=_num_list(hourly["pressure_msl"]),
                temperature_c=_num_list(hourly["temperature_2m"]),
                humidity_pct=_num_list(hourly["relative_humidity_2m"]),
            )
        )
    return series


def trailing_tendency(
    times: list[datetime], values: list[float | None], window_hours: float
) -> list[float | None]:
    """Trailing dP/dt in hPa per hour. Missing if either sample is missing."""
    out: list[float | None] = []
    for index, when in enumerate(times):
        target = when - timedelta(hours=window_hours)
        now = values[index]
        then = _value_near(times, values, target)
        if now is None or then is None:
            out.append(None)
        else:
            out.append((now - then) / window_hours)
    return out


def _value_near(times, values, when: datetime, tolerance_s: float = 600.0):
    best = None
    best_dt = None
    for index, stamp in enumerate(times):
        delta = abs((stamp - when).total_seconds())
        if best_dt is None or delta < best_dt:
            best = index
            best_dt = delta
    if best is None or best_dt is None or best_dt > tolerance_s:
        return None
    return values[best]


class OpenMeteoClient:
    def __init__(self, fetch=None, cache_dir: Path | None = None, sleep=None, today: date | None = None):
        self.fetch = fetch or urllib_fetch
        self.cache_dir = Path(cache_dir) if cache_dir else None
        self.sleep = sleep or time.sleep
        self.today = today or datetime.now(timezone.utc).date()

    def get(self, points: list[tuple[float, float]], start: date, end: date) -> list[WeatherSeries]:
        found: list[WeatherSeries] = []
        for call in plan_calls(start, end, self.today):
            url = build_url(call, points)
            status, payload, headers = self._load(url)
            if status == 429:
                self._backoff(headers)
                status, payload, headers = self._load(url, use_cache=False)
            if status != 200:
                raise RuntimeError(f"Open-Meteo returned HTTP {status} for {url}")
            found.extend(parse_payload(payload, call["source"], points))
            self._maybe_backoff(headers)
        return found

    def _load(self, url: str, use_cache: bool = True):
        cached = self._cache_path(url)
        if use_cache and cached and cached.is_file():
            return 200, json.loads(cached.read_text()), {}
        result = self.fetch(url)
        if not isinstance(result, FetchResult):
            raise TypeError("fetch must return FetchResult")
        if result.status == 200 and cached:
            cached.parent.mkdir(parents=True, exist_ok=True)
            cached.write_bytes(result.body)
        if result.status == 200:
            payload = json.loads(result.body.decode("utf-8"))
        else:
            payload = None
        return result.status, payload, result.headers

    def _cache_path(self, url: str) -> Path | None:
        if self.cache_dir is None:
            return None
        digest = hashlib.sha256(url.encode("utf-8")).hexdigest()
        return self.cache_dir / f"{digest}.json"

    def _maybe_backoff(self, headers: dict[str, str]) -> None:
        remaining = _header(headers, "X-RateLimit-Remaining")
        if remaining is None:
            return
        if float(remaining) < LOW_REMAINING:
            self._backoff(headers)

    def _backoff(self, headers: dict[str, str]) -> None:
        retry = _header(headers, "Retry-After")
        if retry is not None:
            try:
                self.sleep(min(float(retry), 60.0))
                return
            except ValueError:
                pass
        self.sleep(1.0)
