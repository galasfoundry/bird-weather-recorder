"""Open-Meteo client against recorded responses. These tests do not open a socket."""

import json
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import pytest

from bwr_server.weather import (
    ATTRIBUTION,
    ARCHIVE_HOST,
    FORECAST_HOST,
    HOURLY_VARS,
    USER_AGENT,
    FetchResult,
    OpenMeteoClient,
    build_url,
    parse_payload,
    plan_calls,
    request_headers,
    ring_points,
    trailing_tendency,
)

FIXTURES = Path(__file__).resolve().parents[1] / "bwr_server" / "fixtures"
TODAY = date(2026, 12, 10)

# The 24 ring points computed for Bath on 2026-12-10.
EXPECTED_RING = [
    (50, "N", 51.83, -2.36), (50, "NE", 51.697, -1.847), (50, "E", 51.378, -1.64),
    (50, "SE", 51.061, -1.854), (50, "S", 50.93, -2.36), (50, "SW", 51.061, -2.866),
    (50, "W", 51.378, -3.08), (50, "NW", 51.697, -2.873),
    (100, "N", 52.279, -2.36), (100, "NE", 52.011, -1.327), (100, "E", 51.371, -0.919),
    (100, "SE", 50.74, -1.355), (100, "S", 50.481, -2.36), (100, "SW", 50.74, -3.365),
    (100, "W", 51.371, -3.801), (100, "NW", 52.011, -3.393),
    (200, "N", 53.179, -2.36), (200, "NE", 52.634, -0.264), (200, "E", 51.345, 0.52),
    (200, "SE", 50.091, -0.378), (200, "S", 49.581, -2.36), (200, "SW", 50.091, -4.342),
    (200, "W", 51.345, -5.24), (200, "NW", 52.634, -4.456),
]


def _load(name):
    return json.loads((FIXTURES / name).read_text(encoding="utf-8"))


def _params(url):
    query = url.split("?", 1)[1]
    found = {}
    for part in query.split("&"):
        key, value = part.split("=", 1)
        found[key] = value
    return found


def test_ring_matches_the_recorded_geometry():
    assert ring_points() == EXPECTED_RING


def test_archive_url_for_days_older_than_five():
    calls = plan_calls(date(2026, 12, 1), date(2026, 12, 2), TODAY)
    assert len(calls) == 1
    assert calls[0]["host"] == ARCHIVE_HOST
    url = build_url(calls[0], [(51.38, -2.36)])
    params = _params(url)
    assert params["hourly"] == HOURLY_VARS
    assert params["timezone"] == "UTC"
    assert params["cell_selection"] == "nearest"
    assert params["start_date"] == "2026-12-01"
    assert params["end_date"] == "2026-12-02"
    assert "past_days" not in params
    assert url.startswith(ARCHIVE_HOST + "?")


def test_forecast_url_uses_past_days_for_recent_days():
    calls = plan_calls(date(2026, 12, 9), date(2026, 12, 10), TODAY)
    assert len(calls) == 1
    assert calls[0]["host"] == FORECAST_HOST
    url = build_url(calls[0], [(51.38, -2.36)])
    params = _params(url)
    assert params["past_days"] == "1"
    assert params["forecast_days"] == "1"
    assert params["hourly"] == HOURLY_VARS
    assert "start_date" not in params
    assert url.startswith("https://api.open-meteo.com/v1/forecast?")


def test_range_that_crosses_the_archive_lag_is_split():
    calls = plan_calls(date(2026, 12, 1), date(2026, 12, 10), TODAY)
    assert [call["source"] for call in calls] == ["era5_archive", "forecast"]
    assert calls[1]["past_days"] == 5


def test_parse_single_and_multi_location_fixtures():
    bath = parse_payload(_load("archive_bath.json"), "era5_archive", [(51.38, -2.36)])
    assert len(bath) == 1
    assert bath[0].latitude == pytest.approx(51.35325)
    assert bath[0].longitude == pytest.approx(-2.4368286)
    assert bath[0].elevation_m == pytest.approx(30.0)
    assert bath[0].source == "era5_archive"
    assert len(bath[0].times) == 48
    assert bath[0].times[0].tzinfo is not None

    forecast = parse_payload(_load("forecast_bath.json"), "forecast", [(51.38, -2.36)])
    assert forecast[0].latitude == pytest.approx(51.374134)
    assert forecast[0].elevation_m == pytest.approx(30.0)

    hist = parse_payload(_load("histfc_bath.json"), "historical_forecast", [(51.38, -2.36)])
    assert hist[0].latitude == pytest.approx(51.374134)

    points = [(51.38, -2.36)] + [(item[2], item[3]) for item in EXPECTED_RING]
    ring = parse_payload(_load("archive_ring25_3days.json"), "era5_archive", points)
    assert len(ring) == 25
    assert all(item.elevation_m is not None for item in ring)
    assert ring[0].requested_lat == pytest.approx(51.38)
    # The response stores the cell centre, which is not the requested point.
    assert ring[0].latitude != pytest.approx(51.38)


def test_trailing_tendency_is_past_minus_now_over_the_window():
    origin = datetime(2026, 12, 1, tzinfo=timezone.utc)
    times = [origin + timedelta(hours=hour) for hour in range(6)]
    values = [1000.0, 1001.0, 1003.0, 1002.0, 1002.0, 1008.0]
    one = trailing_tendency(times, values, 1)
    three = trailing_tendency(times, values, 3)
    assert one[0] is None
    assert one[5] == pytest.approx(6.0)
    assert three[5] == pytest.approx((1008.0 - 1003.0) / 3.0)


def test_low_remaining_and_429_back_off_without_network(tmp_path):
    body = (FIXTURES / "archive_bath.json").read_bytes()
    calls = {"n": 0}
    slept = []

    def fetch(url):
        calls["n"] += 1
        if calls["n"] == 1:
            return FetchResult(429, b"", {"Retry-After": "2"})
        return FetchResult(200, body, {"X-RateLimit-Remaining": "1"})

    client = OpenMeteoClient(fetch=fetch, sleep=slept.append, today=TODAY, cache_dir=tmp_path / "cache")
    series = client.get([(51.38, -2.36)], date(2026, 12, 1), date(2026, 12, 2))
    assert len(series) == 1
    assert calls["n"] == 2
    assert slept == [2.0, 1.0]

    calls["n"] = 0

    def fetch_ok(url):
        calls["n"] += 1
        return FetchResult(200, body, {"X-RateLimit-Remaining": "500"})

    client.fetch = fetch_ok
    client.get([(51.38, -2.36)], date(2026, 12, 1), date(2026, 12, 2))
    assert calls["n"] == 0  # served from the cache written above


def test_user_agent_names_the_project_and_the_non_commercial_limit():
    headers = request_headers()
    assert "bird-weather-recorder" in headers["User-Agent"]
    assert "non-commercial" in headers["User-Agent"]
    assert "Open-Meteo.com" in ATTRIBUTION
    assert "CC BY 4.0" in ATTRIBUTION
    assert USER_AGENT == headers["User-Agent"]
